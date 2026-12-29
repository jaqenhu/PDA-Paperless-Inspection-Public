package cn.inspection.pda

import android.app.Application
import android.os.SystemClock
import androidx.compose.runtime.*
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import java.io.IOException
import java.time.Instant
import java.util.UUID
import java.util.concurrent.Executors
import kotlinx.coroutines.*

enum class Screen {
    LOGIN,
    PASSWORD,
    HOME,
    ENTRY,
    OK,
    HISTORY,
    DETAIL,
    ACCOUNT,
}

class Session(app: Application) : AndroidViewModel(app) {
    var page by mutableStateOf(Screen.LOGIN)
    var user by mutableStateOf(Obj())
    var overview by mutableStateOf(Obj())
    var draft by mutableStateOf<Obj?>(null)
    var detail by mutableStateOf(Obj())
    var ack by mutableStateOf(Obj())
    var error by mutableStateOf("")
    var busy by mutableStateOf(false)
    var online by mutableStateOf(false)
    var percent by mutableIntStateOf(0)
    var manual by mutableStateOf(false)

    fun zone() = java.time.ZoneId.of(overview.str("zone").ifBlank { "Asia/Shanghai" })

    fun today() = java.time.LocalDate.now(zone())

    var stored by mutableStateOf(false)
    var repeat by mutableStateOf<Obj?>(null)
    var changed by mutableStateOf<Obj?>(null)
    var discard by mutableStateOf(false)
    var camera by mutableStateOf<String?>(null)
    var selectedTask by mutableStateOf<Obj?>(null)
    var base by
        mutableStateOf(
            app.getSharedPreferences("config", 0)
                .getString("url", if (BuildConfig.DEBUG) "http://127.0.0.1:8126" else "https://")!!
        )
    var api = Api(base)
    private val gate = ScanGate()
    private var activity = SystemClock.elapsedRealtime()
    private var job: Job? = null
    private var saveJob: Job? = null
    private var vault: Vault? = null
    private val writer = Executors.newSingleThreadExecutor().asCoroutineDispatcher()
    private val binding
        get() = Vault(getApplication(), "terminal|$base")

    suspend fun bound(address: String) = withContext(writer) {
        try {
            Vault(getApplication(), "terminal|" + address.trim().trimEnd('/'))
                .read()?.str("key").orEmpty().isNotBlank()
        } catch (_: Exception) { false }
    }

    var checkedReceipt by mutableStateOf("")
    private val alternatives = mutableMapOf<Pair<String,String>,Obj>()

    fun switchAnswer(key: String, status: String) {
        if (busy || pending) return
        val current = answers.optJSONObject(key) ?: Obj()
        alternatives[key to current.str("status")] = current
        update(key, alternatives[key to status] ?: if (status.isEmpty()) Obj() else obj("status" to status))
    }

    val pending
        get() = draft?.has("receipt") == true

    val snapshot
        get() = draft?.getJSONObject("snapshot") ?: Obj()

    val answers
        get() = draft?.getJSONObject("answers") ?: Obj()

    val allowed
        get() = page == Screen.HOME && !busy && draft == null && repeat == null && !discard

    fun touch() {
        activity = SystemClock.elapsedRealtime()
    }

    fun checkLock() {
        if (
            page != Screen.LOGIN &&
                SystemClock.elapsedRealtime() - activity >= user.optInt("idle_minutes", 30) * 60000L
        )
            lock("已闲置锁定，请重新登录")
    }

    override fun onCleared() {
        writer.close()
    }

    private fun run(block: suspend () -> Unit) {
        if (busy) return
        busy = true
        error = ""
        percent = 0
        job =
            viewModelScope.launch {
                try {
                    block()
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Denied) {
                    online = true
                    if (e.status == 401 && page != Screen.LOGIN) lock("会话失效，请重新登录")
                    else error = e.message.orEmpty()
                } catch (_: IOException) {
                    online = false
                    error = if (pending) "结果待核实，请恢复内网后查询回执" else "无法连接，请检查内网和服务地址"
                } catch (e: IllegalArgumentException) {
                    error = e.message ?: "输入无效"
                } catch (_: Exception) {
                    error = "未完成操作，请检查本机存储或联系管理员"
                } finally {
                    if (isActive) {
                        busy = false
                        percent = 0
                    }
                }
            }
    }

    private suspend fun request(path: String, body: Obj? = null): Obj {
        val client = api
        return withContext(Dispatchers.IO) { client.request(path, body) { percent = it } }
            .also { online = true }
    }

    fun login(name: String, password: String, key: String) = run {
        base = base.trim().trimEnd('/')
        val token =
            key.trim().ifBlank { withContext(writer) { binding.read()?.str("key").orEmpty() } }
        require(name.isNotBlank() && password.isNotEmpty() && token.isNotBlank()) {
            "首次登录需输入账号、密码和终端凭据"
        }
        api = Api(base)
        request(
            "login",
            obj(
                "client" to "pda",
                "login" to name.trim(),
                "password" to password,
                "terminal_key" to token,
            ),
        )
        val me = request("me")
        require(me.str("terminal_id").isNotBlank()) { "终端未授权" }
        withContext(writer) { binding.write(obj("key" to token).toString()) }
        getApplication<Application>()
            .getSharedPreferences("config", 0)
            .edit()
            .putString("url", base)
            .apply()
        user = me
        touch()
        if (me.optBoolean("must_change")) page = Screen.PASSWORD else start()
    }

    fun password(value: String) = run {
        require(value.length >= 10) { "新密码至少 10 位" }
        request("password", obj("password" to value))
        start()
    }

    private suspend fun start() {
        val file =
            Vault(getApplication(), "draft|$base|${user.str("id")}|${user.str("terminal_id")}")
        val restored = withContext(writer) { file.read() }
        vault = file
        draft = restored
        stored = restored != null
        page = Screen.HOME
        overview = request("inspection/overview")
    }

    fun lock(reason: String = "") {
        alternatives.clear()
        checkedReceipt = ""
        persist()
        job?.cancel()
        val old = api
        viewModelScope.launch(Dispatchers.IO) { runCatching { old.request("logout", Obj()) } }
        api = Api(base)
        user = Obj()
        overview = Obj()
        detail = Obj()
        ack = Obj()
        draft = null
        vault = null
        camera = null
        repeat = null
        changed = null
        selectedTask = null
        discard = false
        stored = false
        manual = false
        online = false
        busy = false
        error = reason
        page = Screen.LOGIN
    }

    fun refresh(screen: Screen) = run {
        page = screen
        overview = request("inspection/overview")
    }

    fun record(id: Long) = run {
        detail = request("inspection/records/$id")
        page = Screen.DETAIL
    }

    fun scan(code: String) {
        val raw = code.trim()
        if (!gate.accept(raw, SystemClock.elapsedRealtime(), allowed)) return
        run {
            val input = obj("data" to raw, "makeup" to selectedTask?.opt("id"))
            val ctx = request("inspection/scan", input)
            val fresh =
                ctx.put("data", raw).put("answers", Obj()).put("makeup", input.opt("makeup"))
            selectedTask = null
            if (!fresh.isNull("repeat")) repeat = fresh else open(fresh)
        }
    }

    fun open(data: Obj) {
        alternatives.clear()
        changed = null
        repeat = null
        error = ""
        manual = false
        draft = data
        page = Screen.ENTRY
        persist()
    }

    fun correct() {
        if (draft != null) {
            error = "请先处理未提交草稿"
            return
        }
        open(
            obj(
                "snapshot" to detail.getJSONObject("snapshot"),
                "edit" to detail.getLong("id"),
                "rev" to detail.getInt("rev"),
                "answers" to
                    detail.rows("revisions").first().getJSONObject("result").getJSONObject("values"),
            )
        )
    }

    private fun set(d: Obj) {
        draft = d
        stored = false
        saveJob?.cancel()
        saveJob =
            viewModelScope.launch {
                delay(320)
                persist()
            }
    }

    private fun copy(o: Obj) = Obj().apply { for (k in o.keys()) put(k, o.get(k)) }

    fun update(k: String, value: Obj) {
        if (pending || busy) return
        val d = draft ?: return
        set(copy(d).put("answers", copy(answers).put(k, value)))
    }

    fun reason(v: String) {
        draft?.let { set(copy(it).put("reason", v)) }
    }

    fun persist() {
        val file = vault ?: return
        val data = draft ?: return
        viewModelScope.launch {
            try {
                withContext(writer) { file.write(data.toString()) }
                if (data === draft) stored = true
            } catch (_: Exception) {
                if (data === draft) {
                    stored = false
                    error = "本机写入失败，请勿退出"
                }
            }
        }
    }

    fun pause() = run {
        val d = draft ?: return@run
        saveJob?.cancel()
        val file = vault!!
        withContext(writer) { file.write(d.toString()) }
        stored = true
        page = Screen.HOME
    }

    private suspend fun clear() {
        saveJob?.cancel()
        val file = vault!!
        withContext(writer) { file.clear() }
        alternatives.clear()
        checkedReceipt = ""
        draft = null
        stored = false
        repeat = null
        changed = null
        discard = false
    }

    fun abandon() = run {
        if (!pending) {
            clear()
            page = Screen.HOME
        }
    }

    private suspend fun done(result: Obj) {
        val s = snapshot
        val number = result.getLong("id")
        clear()
        ack =
            obj(
                "id" to number,
                "code" to s.str("code"),
                "name" to s.str("name"),
                "submitted" to result.optString("submitted", Instant.now().toString()),
                "zone" to s.str("zone"),
                "faults" to result.optInt("faults"),
                "edited" to result.has("rev"),
            )
        page = Screen.OK
    }

    // Called by the visible screen only. A navigation or manual operation cancels this poll.
    suspend fun reconcile(receipt: String): Boolean {
        val client = api
        try {
            val result = withContext(Dispatchers.IO) { client.request("inspection/receipt/$receipt") }
            if (client === api && !busy && draft?.str("receipt") == receipt) {
                online = true
                run { done(result) }
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Denied) {
            if (client !== api || busy || draft?.str("receipt") != receipt) return false
            when (e.status) {
                401 -> lock("会话失效，请重新登录")
                404 -> {
                    online = true
                    checkedReceipt = receipt
                    error = "暂未查到回执，请核对原稿后确认重试"
                }
                else -> return e.status >= 500
            }
        } catch (_: IOException) {
            return true
        } catch (_: Exception) {
            return false
        }
        return false
    }

    fun lookup() = run {
        val d = draft ?: return@run
        if (!pending) return@run
        try {
            done(request("inspection/receipt/" + d.str("receipt")))
        } catch (e: Denied) {
            if (e.status != 404) throw e
            checkedReceipt = d.str("receipt")
            error = "暂未查到回执，请核对原稿后确认重试"
        }
    }

    fun submit() = run {
        checkedReceipt = ""
        val d = draft ?: return@run
        if (d.has("edit")) {
            require(d.str("reason").isNotBlank()) { "请填写更正原因" }
            val result =
                request(
                    "inspection/records/${d.getLong("edit")}/edit",
                    obj("rev" to d.getInt("rev"), "answers" to answers, "reason" to d.str("reason")),
                )
            done(result)
            return@run
        }
        if (pending) {
            try {
                done(request("inspection/receipt/" + d.str("receipt")))
                return@run
            } catch (e: Denied) {
                if (e.status != 404) throw e
            }
        }
        val queued =
            if (pending) d
            else
                copy(d)
                    .put("receipt", UUID.randomUUID().toString())
                    .put("collected", Instant.now().toString())
        saveJob?.cancel()
        val file = vault!!
        withContext(writer) { file.write(queued.toString()) }
        draft = queued
        stored = true
        val result =
            try {
                request("inspection/submit", pendingBody(queued))
            } catch (e: Denied) {
                if (e.status in listOf(400, 409, 413, 422)) unfreeze(queued)
                throw e
            }
        if (result.has("id")) {
            done(result)
            return@run
        }
        if (!result.has("conflict")) throw IOException()
        unfreeze(queued)
        if (result.has("current")) {
            changed =
                result
                    .getJSONObject("current")
                    .put("data", d.str("data"))
                    .put("makeup", d.opt("makeup"))
                    .put("answers", Obj())
        } else repeat = copy(draft!!).put("repeat", result.opt("duplicate"))
    }

    private fun unfreeze(q: Obj) {
        val working = copy(q)
        working.remove("receipt")
        working.remove("collected")
        draft = working
        persist()
    }

    fun replace() {
        val next = changed ?: return
        changed = null
        if (!next.isNull("repeat")) repeat = next else open(next)
    }
}
