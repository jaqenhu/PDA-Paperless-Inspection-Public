package cn.inspection.pda

import android.os.Bundle
import android.view.KeyEvent
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.animation.*
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.List
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.text.*
import androidx.compose.ui.text.font.*
import androidx.compose.ui.text.input.*
import androidx.compose.ui.unit.*
import androidx.lifecycle.lifecycleScope
import java.time.LocalTime
import kotlinx.coroutines.*

class MainActivity : ComponentActivity() {
    private val session by viewModels<Session>()
    private val buffer = StringBuilder()
    private var last = 0L

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        if (!BuildConfig.UI_FIXTURE) window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        if (BuildConfig.UI_FIXTURE && intent.getBooleanExtra("voiceTest", false))
            lifecycleScope.launch(Dispatchers.IO) { voiceDiagnostics(applicationContext) }
        enableEdgeToEdge()
        lifecycleScope.launch {
            while (isActive) {
                delay(1000)
                session.checkLock()
            }
        }
        setContent { App(session) }
    }

    override fun onUserInteraction() {
        super.onUserInteraction()
        session.touch()
    }

    override fun onResume() {
        super.onResume()
        session.checkLock()
    }

    override fun onPause() {
        buffer.clear()
        session.persist()
        super.onPause()
    }

    override fun dispatchKeyEvent(e: KeyEvent): Boolean {
        val enter =
            e.keyCode == KeyEvent.KEYCODE_ENTER || e.keyCode == KeyEvent.KEYCODE_NUMPAD_ENTER
        val keyboard = e.flags and KeyEvent.FLAG_SOFT_KEYBOARD == 0
        val home = session.page == Screen.HOME && !session.manual
        // A keyboard-wedge reader can emit virtual key events as well as a physical Enter.
        // Never let its trailing Enter activate the currently focused action.
        val guard = keyboard && (e.deviceId >= 0 || home || enter || session.page == Screen.ENTRY)
        if (guard && session.page != Screen.LOGIN && session.page != Screen.PASSWORD) {
            if (enter || e.unicodeChar >= 32) {
                if (e.action == KeyEvent.ACTION_DOWN && e.repeatCount == 0) {
                    if (e.eventTime - last > 500) buffer.clear()
                    last = e.eventTime
                    if (!session.allowed) buffer.clear()
                    else if (enter) {
                        session.scan(buffer.toString())
                        buffer.clear()
                    } else if (buffer.length < 1025) buffer.appendCodePoint(e.unicodeChar)
                }
                return true
            }
        }
        return super.dispatchKeyEvent(e)
    }
}

val Blue = Color(0xFF1555F5)
val colors
    @Composable get() = MaterialTheme.colorScheme
val good
    @Composable get() = if (isSystemInDarkTheme()) Color(0xFF6AE7A0) else Color(0xFF108434)
val amber
    @Composable get() = if (isSystemInDarkTheme()) Color(0xFFFFBE68) else Color(0xFFB95800)
val numbers = FontFamily(Font(R.font.digits_400), Font(R.font.digits_700, FontWeight.Bold))
val shape = RoundedCornerShape(12.dp)
val full = Modifier.fillMaxWidth()

@Composable
fun T(
    value: String,
    size: Int = 16,
    bold: Boolean = false,
    color: Color = colors.onSurface,
    mod: Modifier = Modifier,
) {
    val text =
        remember(value) {
            buildAnnotatedString {
                append(value)
                Regex("[0-9]+").findAll(value).forEach {
                    addStyle(
                        SpanStyle(fontFamily = numbers, fontFeatureSettings = "tnum,lnum"),
                        it.range.first,
                        it.range.last + 1,
                    )
                }
            }
        }
    Text(
        text,
        mod,
        color,
        fontSize = size.sp,
        fontWeight = if (bold) FontWeight.Bold else FontWeight.Normal,
        lineHeight = (size * 1.38).sp,
    )
}

@Composable
fun Panel(mod: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Surface(
        mod.fillMaxWidth(),
        shape,
        colors.surface,
        border = BorderStroke(1.dp, colors.outlineVariant),
    ) {
        Column(
            Modifier.padding(12.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp),
            content = content,
        )
    }
}

@Composable
fun Line(content: @Composable RowScope.() -> Unit) {
    Row(
        full,
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        content = content,
    )
}

@Composable
fun Primary(label: String, enabled: Boolean = true, click: () -> Unit) {
    Button(
        click,
        full.heightIn(min = 50.dp),
        enabled,
        shape = RoundedCornerShape(9.dp),
        colors = ButtonDefaults.buttonColors(containerColor = Blue),
    ) {
        T(label, 18, true, Color.White)
    }
}

@Composable
fun Link(text: String, onClick: () -> Unit) {
    TextButton(onClick, contentPadding = PaddingValues(horizontal = 8.dp)) {
        T(text, 16, true, colors.primary)
    }
}

@Composable
fun Input(
    label: String,
    value: String,
    secret: Boolean = false,
    modifier: Modifier = full,
    change: (String) -> Unit,
) {
    OutlinedTextField(
        value,
        change,
        modifier,
        label = { T(label, 14, false, colors.onSurfaceVariant) },
        singleLine = true,
        visualTransformation =
            if (secret) PasswordVisualTransformation() else VisualTransformation.None,
        keyboardOptions =
            androidx.compose.foundation.text.KeyboardOptions(
                keyboardType = if (secret) KeyboardType.Password else KeyboardType.Text
            ),
    )
}

@Composable
fun TitleBar(name: String, back: (() -> Unit)? = null, end: @Composable () -> Unit = {}) {
    Surface(color = colors.surface) {
        Row(
            full.heightIn(min = 56.dp).padding(horizontal = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (back != null) IconButton(back) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "返回") }
            else
                Image(
                    androidx.compose.ui.res.painterResource(R.drawable.mark),
                    "",
                    Modifier.padding(6.dp).size(30.dp),
                )
            T(name, 20, true, mod = Modifier.weight(1f))
            end()
        }
    }
}

@Composable
fun Ask(title: String, message: String, ok: String, cancel: () -> Unit, yes: () -> Unit) {
    AlertDialog(
        onDismissRequest = cancel,
        title = { T(title, 20, true) },
        text = { T(message) },
        confirmButton = { Link(ok, yes) },
        dismissButton = { Link("取消", cancel) },
    )
}

@Composable
fun App(vm: Session) {
    val dark = isSystemInDarkTheme()
    val scheme =
        if (dark)
            darkColorScheme(
                primary = Color(0xFF85ADFF),
                surface = Color(0xFF152137),
                background = Color(0xFF0D1525),
                onSurface = Color(0xFFF1F5FF),
                outlineVariant = Color(0xFF314361),
            )
        else
            lightColorScheme(
                primary = Blue,
                surface = Color.White,
                background = Color(0xFFF3F6FB),
                onSurface = Color(0xFF111827),
                onSurfaceVariant = Color(0xFF52617A),
                outlineVariant = Color(0xFFDDE5F1),
                error = Color(0xFFCF2438),
            )
    MaterialTheme(colorScheme = scheme) {
        val entry = vm.page == Screen.ENTRY
        val receipt = vm.draft?.str("receipt").orEmpty()
        // Read-only reconciliation. Only an explicit submit can resend the payload.
        LaunchedEffect(receipt, vm.page, vm.busy, vm.checkedReceipt) {
            if (receipt.isNotBlank() && receipt != vm.checkedReceipt && !vm.busy &&
                (entry || vm.page == Screen.HOME)) {
                delay(1200L)
                var interval = 5000L
                while (!vm.busy && receipt == vm.draft?.str("receipt") && vm.reconcile(receipt)) {
                    delay(interval)
                    interval = minOf(30000L, interval * 2)
                }
            }
        }
        val root = vm.page in listOf(Screen.HOME, Screen.ACCOUNT, Screen.HISTORY)
        val back: () -> Unit = {
            when {
                vm.busy -> Unit
                vm.camera != null -> vm.camera = null
                entry -> vm.pause()
                vm.page == Screen.DETAIL -> vm.page = Screen.HISTORY
                vm.page == Screen.PASSWORD -> vm.lock()
                else -> vm.page = Screen.HOME
            }
        }
        BackHandler(vm.page != Screen.LOGIN && vm.page != Screen.HOME) { back() }
        Column(
            Modifier.fillMaxSize().background(scheme.background).safeDrawingPadding().imePadding()
        ) {
            if (vm.camera != null) {
                CameraPage(vm)
                return@Column
            }
            if (root)
                TitleBar(
                    when (vm.page) {
                        Screen.HISTORY -> "我的记录"
                        Screen.ACCOUNT -> "我的账号"
                        else -> "设备巡检"
                    }
                ) {
                    T(
                        if (vm.online) "● 内网已连接" else "● 未连接",
                        13,
                        false,
                        if (vm.online) good else amber,
                    )
                    IconButton({ vm.refresh(vm.page) }) {
                        Icon(Icons.Default.Refresh, "刷新", tint = scheme.primary)
                    }
                }
            else if (entry)
                TitleBar(if (vm.draft?.has("edit") == true) "更正巡检" else "设备巡检", back) {
                    Link("暂存") { vm.pause() }
                    if (!vm.pending && !vm.busy) Link("放弃") { vm.discard = true }
                }
            else if (vm.page == Screen.DETAIL) TitleBar("巡检详情", back)
            if (vm.busy) {
                if (vm.percent > 0)
                    LinearProgressIndicator(progress = { vm.percent / 100f }, modifier = full)
                else LinearProgressIndicator(full)
            }
            if (vm.error.isNotEmpty())
                Row(
                    full
                        .clickable { vm.error = "" }
                        .background(scheme.error.copy(.08f))
                        .padding(12.dp)
                ) {
                    T(vm.error, 15, true, scheme.error)
                }
            key(vm.page) {
                val transition = remember { Animatable(0f) }
                LaunchedEffect(Unit) { transition.animateTo(1f, tween(150)) }
                Box(
                    full.weight(1f).graphicsLayer {
                        alpha = .65f + .35f * transition.value
                        translationY = (1f - transition.value) * 4.dp.toPx()
                    },
                    contentAlignment = Alignment.TopCenter,
                ) {
                    when (vm.page) {
                        Screen.LOGIN,
                        Screen.PASSWORD -> Login(vm)
                        Screen.HOME -> Home(vm)
                        Screen.ENTRY -> Entry(vm)
                        Screen.HISTORY -> History(vm)
                        Screen.DETAIL -> Detail(vm)
                        Screen.OK -> Success(vm)
                        Screen.ACCOUNT -> Account(vm)
                    }
                }
            }
            if (root)
                Surface(color = scheme.surface) {
                    Line {
                        listOf(
                                Triple(Screen.HOME, "首页", Icons.Default.Home),
                                Triple(Screen.HISTORY, "我的记录", Icons.AutoMirrored.Filled.List),
                                Triple(Screen.ACCOUNT, "我的账号", Icons.Default.Person),
                            )
                            .forEach { (page, name, icon) ->
                                val tint by
                                    animateColorAsState(
                                        if (page == vm.page) scheme.primary
                                        else scheme.onSurfaceVariant,
                                        tween(140),
                                        label = "导航",
                                    )
                                Column(
                                    Modifier.weight(1f)
                                        .clickable { vm.refresh(page) }
                                        .padding(8.dp),
                                    horizontalAlignment = Alignment.CenterHorizontally,
                                ) {
                                    Icon(icon, null, tint = tint)
                                    T(name, 14, page == vm.page, tint)
                                }
                            }
                    }
                }
        }
        vm.repeat?.let { next ->
            Ask(
                "本周期已巡检",
                "已有记录 #${next.optLong("repeat")}。复查会新增独立流水，任务只计一次。",
                "新增复查",
                { vm.repeat = null },
            ) {
                vm.open(next)
            }
        }
        vm.changed?.let { next ->
            val current = next.getJSONObject("snapshot")
            val old = vm.snapshot.items().associateBy { it.str("code") }
            val fresh = current.items().associateBy { it.str("code") }
            val changes = (old.keys + fresh.keys).mapNotNull { key ->
                val a = old[key]
                val b = fresh[key]
                when {
                    a == null -> "新增 " + b!!.str("label")
                    b == null -> "移除 " + a.str("label")
                    a.toString() != b.toString() -> "变更 " + b.str("label")
                    else -> null
                }
            }
            fun describe(x: Obj) =
                "${x.str("location")} · ${x.str("project").ifBlank { "通用" }} · V${x.optInt("version")} · ${x.str("production")} ${x.str("shift")}"
            Ask(
                "开表信息已变化",
                "原稿 " +
                    describe(vm.snapshot) +
                    "\n当前 " +
                    describe(current) +
                    (if (changes.isEmpty()) "\n设备、任务或排班信息发生变化" else
                        "\n共 ${changes.size} 项变化：" + changes.take(3).joinToString("、")) +
                    "\n重新开表会清空旧值和照片。",
                "重新填写",
                { vm.changed = null },
            ) {
                vm.replace()
            }
        }
        if (vm.discard)
            Ask("放弃本次填写？", "本机草稿和未提交照片将一并清除。", "放弃", { vm.discard = false }) { vm.abandon() }
    }
}

@Composable
fun Stack(content: @Composable ColumnScope.() -> Unit) {
    Column(
        Modifier.widthIn(max = 600.dp)
            .fillMaxWidth()
            .verticalScroll(rememberScrollState())
            .padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
        content = content,
    )
}

@Composable
fun Login(vm: Session) {
    var login by remember { mutableStateOf("") }
    var password by remember { mutableStateOf("") }
    var token by remember { mutableStateOf("") }
    val first = vm.page == Screen.PASSWORD
    var setup by remember { mutableStateOf(false) }
    var bound by remember { mutableStateOf<Boolean?>(null) }
    LaunchedEffect(vm.base,first) {
        if (!first) {
            bound = vm.bound(vm.base)
            if (bound == false) setup = true
        }
    }
    Stack {
        Spacer(Modifier.height(34.dp))
        Image(androidx.compose.ui.res.painterResource(R.drawable.mark), null, Modifier.size(56.dp))
        T(if (first) "更新初始密码" else "设备巡检", 29, true)
        if (!first) {
            if (setup) Input("内网服务地址", vm.base) {
                if (!vm.busy) { vm.base = it; token = ""; bound = null }
            }
            Input("账号", login) { login = it }
        }
        Input(if (first) "新密码（至少 10 位）" else "密码", password, true) { password = it }
        if (!first && setup) Input(if (bound == true) "更换终端凭据（选填）" else "终端凭据", token, true) { token = it }
        if (!first && bound == true) Link(if (setup) "收起终端设置" else "终端设置") {
            setup = !setup
            token = ""
        }
        Primary(if (first) "保存新密码" else "登录", !vm.busy) {
            if (first) vm.password(password) else vm.login(login, password, token)
            password = ""
            token = ""
        }
        if (first) Link("退出") { vm.lock() }
    }
}

@Composable
fun Home(vm: Session) {
    val o = vm.overview
    val tasks =
        remember(o) {
            o.rows("tasks")
                .filter { it.str("status") in listOf("待检", "漏检") }
                .sortedWith(compareBy<Obj> { it.str("status") != "漏检" }.thenBy { it.str("ends") })
        }
    val today = vm.today().toString()
    val count = remember(o, today) { o.rows("records").count { it.str("calendar_day") == today } }
    var manual by vm::manual
    var input by remember { mutableStateOf("") }
    Stack {
        var more by remember { mutableStateOf(false) }
        val greeting =
            when (LocalTime.now(vm.zone()).hour) {
                in 5..11 -> "上午好"
                in 12..17 -> "下午好"
                else -> "晚上好"
            }
        T(greeting + "，" + vm.user.str("name"), 27, true)
        T(
            listOf(vm.user.str("shop_name"), vm.user.str("duty"), o.str("dutyShift"))
                .filter { it.isNotEmpty() }
                .joinToString("  ·  "),
            15,
            false,
            colors.onSurfaceVariant,
        )
        if (vm.draft != null) {
            Panel {
                T(vm.snapshot.str("code") + "　" + vm.snapshot.str("name"), 19, true)
                T(
                    if (vm.pending) "结果待核实，需查询原回执" else if (vm.stored) "已暂存，未提交" else "正在保存",
                    15,
                    true,
                    amber,
                )
                Primary(if (vm.pending) "恢复并核对回执" else "继续填写", !vm.busy) {
                    vm.page = Screen.ENTRY
                    if (vm.pending) vm.lookup()
                }
            }
        } else {
            Surface(
                onClick = { manual = !manual },
                modifier = full.heightIn(min = 180.dp),
                color = Blue,
                shape = shape,
            ) {
                Column(
                    Modifier.padding(16.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.Center,
                ) {
                    Image(
                        androidx.compose.ui.res.painterResource(R.drawable.scan),
                        null,
                        Modifier.size(68.dp),
                    )
                    T("扫码巡检", 27, true, Color.White)
                    T("按下机身扫码键", 15, false, Color.White)
                    T(if (manual) "收起手动输入" else "无法扫码？点击手动输入", 15, true, Color.White)
                }
            }
            vm.selectedTask?.let {
                Line {
                    T("补检 " + it.str("device"), mod = Modifier.weight(1f))
                    Link("取消补检") { vm.selectedTask = null }
                }
            }
            if (manual) {
                Input("粘贴完整二维码链接", input) { input = it }
                Primary("识别设备", input.isNotBlank() && !vm.busy) { vm.scan(input) }
            }
        }
        Panel {
            Line {
                listOf(
                        Triple("今日已检", count, good),
                        Triple("待检", tasks.count { it.str("status") == "待检" }, amber),
                        Triple("漏检", tasks.count { it.str("status") == "漏检" }, colors.error),
                    )
                    .forEach { (name, n, c) ->
                        Column(
                            Modifier.weight(1f),
                            horizontalAlignment = Alignment.CenterHorizontally,
                        ) {
                            T(n.toString(), 30, true, c)
                            T(name, 14)
                        }
                    }
            }
        }
        Line {
            T("待检设备", 20, true, mod = Modifier.weight(1f))
            if (tasks.size > 4) Link(if (more) "收起" else "查看全部") { more = !more }
        }
        if (tasks.isEmpty()) T("当前没有待检任务，可直接扫码巡检。", 15, false, colors.onSurfaceVariant)
        tasks.take(if (more) tasks.size else 4).forEach { t ->
            Panel {
                Line {
                    Column(Modifier.weight(1f)) {
                        T(t.str("device") + "  " + t.str("name"), 17, true)
                        T("截止 " + localTime(t.str("ends"), t.str("zone")), 14)
                    }
                    if (t.str("status") == "漏检")
                        Link("补检") {
                            vm.selectedTask = t
                            manual = false
                        }
                    else T("待检", 15, true, amber)
                }
            }
        }
    }
}

@Composable
fun Account(vm: Session) {
    Stack {
        Panel {
            T(vm.user.str("name"), 24, true)
            T(vm.user.str("shop_name") + " · " + vm.user.str("role_name"))
            T("闲置 " + vm.user.optInt("idle_minutes") + " 分钟自动锁定")
            T(vm.base, 14, false, colors.onSurfaceVariant)
        }
        T("退出后草稿仅限原账号在本终端重新登录后恢复。")
        Primary("退出并换人") { vm.lock() }
    }
}

@Composable
fun Success(vm: Session) {
    LaunchedEffect(vm.ack) {
        delay(4500)
        vm.refresh(Screen.HOME)
    }
    val a = vm.ack
    Stack {
        Spacer(Modifier.height(38.dp))
        Icon(
            Icons.Default.CheckCircle,
            null,
            Modifier.size(80.dp).align(Alignment.CenterHorizontally),
            tint = good,
        )
        T(
            if (a.optBoolean("edited")) "更正成功" else "提交成功",
            29,
            true,
            mod = Modifier.align(Alignment.CenterHorizontally),
        )
        T(
            a.str("code") + "  " + a.str("name"),
            19,
            true,
            mod = Modifier.align(Alignment.CenterHorizontally),
        )
        Panel {
            T("记录编号　#" + a.optLong("id"))
            T("操作时间　" + localTime(a.str("submitted"), a.str("zone")))
            T("巡检人　" + vm.user.str("name"))
            if (!a.optBoolean("edited")) T("异常项目　" + a.optInt("faults") + " 项")
        }
        if (a.optInt("faults") > 0) T("待处理 · 异常已提交至管理端", 16, true, amber)
        Primary("继续扫码") { vm.refresh(Screen.HOME) }
        Link("查看记录") { vm.record(a.getLong("id")) }
    }
}
