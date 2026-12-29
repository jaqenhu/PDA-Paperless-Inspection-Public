package cn.inspection.pda

import android.app.DatePickerDialog
import android.app.TimePickerDialog
import android.graphics.BitmapFactory
import android.util.Base64
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.*
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.*
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.*
import java.time.LocalDate
import java.time.LocalTime
import java.time.format.DateTimeFormatter
import kotlinx.coroutines.*
import org.json.JSONArray

@Composable
fun Equipment(s: Obj, vm: Session, last: Obj? = null, history: Boolean = false) {
    Panel {
        T(s.str("code") + "   " + s.str("name"), 19, true)
        T(
            listOf(
                    s.str("processName"),
                    s.str("location"),
                    "项目 " + s.str("project").ifEmpty { "通用" },
                )
                .joinToString(" · "),
            15,
        )
        T(
            vm.user.str("name") +
                " · " +
                s.str("shift") +
                " · V" +
                s.optInt("version") +
                if (s.optBoolean("substitute")) " · 代检" else "",
            14,
            false,
            colors.onSurfaceVariant,
        )
        if (!history)
            if (last != null)
                Line {
                    T(
                        "上次巡检 " +
                            localTime(last.str("submitted"), s.str("zone")) +
                            " " +
                            last.str("actor"),
                        14,
                        mod = Modifier.weight(1f),
                    )
                    StateTag(last.str("status"))
                }
            else T("首次巡检", 14, false, colors.primary)
    }
}

@Composable
fun StateTag(text: String) {
    val color =
        when (text) {
            "正常",
            "已处理" -> good
            "异常" -> colors.error
            else -> amber
        }
    Surface(shape = shape, color = color.copy(.1f)) {
        T(text, 14, true, color, Modifier.padding(horizontal = 9.dp, vertical = 3.dp))
    }
}

@Composable
fun Entry(vm: Session) {
    val draft = vm.draft ?: return
    val s = vm.snapshot
    val items = remember(s) { s.items() }
    val answers = vm.answers
    val checks = remember(s, answers) { items.map { validate(it, answers.answer(it)) } }
    val required = items.count { !it.readonly() }
    val filled = checks.count { it.filled }
    val faults = checks.count { it.fault.isNotEmpty() }
    val groups = remember(s) { items.map { it.str("group") }.distinct() }
    val scroll = rememberLazyListState()
    var tried by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val editing = draft.has("edit")
    val locked = vm.busy || vm.pending
    Column(Modifier.widthIn(max = 620.dp).fillMaxSize()) {
        Column(full.padding(horizontal = 12.dp, vertical = 6.dp)) {
            Line {
                T("填写进度", 14)
                LinearProgressIndicator(
                    progress = { filled.toFloat() / required.coerceAtLeast(1) },
                    modifier = Modifier.weight(1f).height(8.dp),
                )
                T("$filled/$required", 15, true)
            }
            if (groups.size > 1)
                Row(full.horizontalScroll(rememberScrollState())) {
                    groups.forEach { g ->
                        Link(g) {
                            scope.launch {
                                scroll.scrollToItem(items.indexOfFirst { it.str("group") == g } + 1)
                            }
                        }
                    }
                }
            if (vm.pending) T("请核对原提交结果，未确认前请勿重新填写。", 14, true, amber)
        }
        LazyColumn(
            Modifier.weight(1f),
            state = scroll,
            contentPadding = PaddingValues(12.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            item {
                Equipment(s, vm, draft.optJSONObject("last"), editing)
                if (editing)
                    Input("更正原因（必填）", draft.str("reason")) { if (!locked) vm.reason(it.take(500)) }
            }
            itemsIndexed(items, key = { _, i -> i.str("code") }) { n, i ->
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (items.getOrNull(n - 1)?.str("group") != i.str("group"))
                        T(i.str("group"), 19, true)
                    Field(vm, i, n, answers.answer(i), checks[n], tried, locked)
                }
            }
        }
        Surface(color = colors.surface) {
            Column(
                full.padding(horizontal = 12.dp, vertical = 8.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                if (faults > 0) T("$faults 项异常", 15, true, colors.error)
                Primary(
                    when {
                        vm.pending -> "核对回执并重试"
                        editing -> "确认更正"
                        else -> "提交巡检"
                    },
                    !vm.busy,
                ) {
                    tried = true
                    val wrong = checks.indexOfFirst { it.error.isNotEmpty() }
                    when {
                        editing && draft.str("reason").isBlank() -> {
                            vm.error = "请填写更正原因"
                            scope.launch { scroll.scrollToItem(0) }
                        }
                        wrong >= 0 -> scope.launch { scroll.scrollToItem(wrong + 1) }
                        else -> vm.submit()
                    }
                }
            }
        }
    }
}

@Composable
fun DatePicker(value: LocalDate, onDate: (LocalDate) -> Unit) {
    val context = LocalContext.current
    Link(value.toString()) {
        DatePickerDialog(
                context,
                { _, y, m, d -> onDate(LocalDate.of(y, m + 1, d)) },
                value.year,
                value.monthValue - 1,
                value.dayOfMonth,
            )
            .show()
    }
}

@Composable
fun Field(vm: Session, i: Obj, n: Int, a: Obj, check: Check, tried: Boolean, locked: Boolean) {
    val type = i.str("type")
    val key = i.str("code")
    val value = if (a.optJSONArray("value") == null) a.str("value") else ""
    val status = a.str("status")
    val fault = check.fault.isNotBlank()
    val message = check.fault.ifEmpty { if (tried || value.isNotBlank()) check.error else "" }
    fun save(v: Any) {
        if (!locked) vm.update(key, obj("value" to v))
    }
    Line {
        Surface(shape = shape, color = colors.primary.copy(.1f)) {
            T(
                (n + 1).toString().padStart(2, '0'),
                14,
                true,
                colors.primary,
                Modifier.padding(horizontal = 6.dp),
            )
        }
        T(
            i.str("label") + if (!i.optBoolean("required") && !i.readonly()) "（选填）" else "",
            16,
            true,
            mod = Modifier.weight(1f),
        )
        if (type == "数值")
            T(
                "标准 " + standard(i),
                14,
                false,
                colors.onSurfaceVariant,
                Modifier.widthIn(max = 165.dp),
            )
    }
    if (i.str("instructions").isNotBlank())
        T(i.str("instructions"), 15, false, colors.onSurfaceVariant)
    if (i.str("image").isNotEmpty()) Picture(i.str("image"), vm, true)
    if (i.optBoolean("na") || i.optBoolean("unavailable")) {
        Row(full.horizontalScroll(rememberScrollState())) {
            for (x in listOf("实测", "不适用", "无法检测")) {
                if (
                    x == "不适用" && !i.optBoolean("na") || x == "无法检测" && !i.optBoolean("unavailable")
                )
                    continue
                Link((if (x == status.ifBlank { "实测" }) "✓ " else "") + x) {
                    if (!locked && x != status.ifBlank { "实测" })
                        vm.switchAnswer(key, if (x == "实测") "" else x)
                }
            }
        }
    }
    if (status != "") {
        Input(if (i.optBoolean("reason")) "原因（必填）" else "原因", a.str("reason")) {
            if (!locked) vm.update(key, obj("status" to status, "reason" to it.take(500)))
        }
    } else
        when (type) {
            "数值",
            "短文本",
            "长文本" -> {
                val numeric = type == "数值"
                val fg = if (fault) colors.error else colors.onSurface
                val style =
                    TextStyle(
                        fontSize = if (numeric) 27.sp else 16.sp,
                        fontWeight = if (numeric) FontWeight.Bold else FontWeight.Normal,
                        color = fg,
                        fontFeatureSettings = "tnum,lnum",
                    )
                OutlinedTextField(
                    value,
                    { if (it.length <= i.optInt("length", 200)) save(it) },
                    full,
                    readOnly = locked,
                    singleLine = type != "长文本",
                    minLines = if (type == "长文本") 2 else 1,
                    textStyle = style,
                    shape = shape,
                    isError = message.isNotBlank(),
                    visualTransformation = DigitTransform,
                    colors =
                        OutlinedTextFieldDefaults.colors(
                            unfocusedContainerColor = colors.surface,
                            focusedContainerColor = colors.surface,
                            errorContainerColor = colors.error.copy(.075f),
                        ),
                    keyboardOptions =
                        KeyboardOptions(
                            keyboardType = if (numeric) KeyboardType.Decimal else KeyboardType.Text
                        ),
                    trailingIcon =
                        if (
                            !locked &&
                                i.optBoolean("voice") &&
                                vm.snapshot.optBoolean("voiceEnabled")
                        ) {
                            { VoiceInput(i) { save(it) } }
                        } else null,
                    suffix = { if (numeric) T(i.str("unit"), 15) },
                )
            }
            "单选",
            "多选" -> {
                val multi = type == "多选"
                val selected = if (multi) a.strings("value") else listOf(value)
                i.strings("options").chunked(2).forEach { pair ->
                    Line {
                        for (option in pair) {
                            val on = option in selected
                            val tint = if (on) colors.primary else colors.outline
                            Surface(
                                onClick = {
                                    if (multi)
                                        save(
                                            JSONArray(
                                                if (on) selected - option else selected + option
                                            )
                                        )
                                    else save(if (on) "" else option)
                                },
                                modifier = Modifier.weight(1f).heightIn(min = 48.dp),
                                enabled = !locked,
                                shape = shape,
                                border = BorderStroke(1.dp, tint),
                                color = if (on) colors.primary.copy(.09f) else colors.surface,
                            ) {
                                Box(Modifier.padding(8.dp), contentAlignment = Alignment.Center) {
                                    T(
                                        (if (on) "✓  " else "") + option,
                                        17,
                                        on,
                                        if (on) tint else colors.onSurface,
                                    )
                                }
                            }
                        }
                    }
                }
            }
            "下拉" -> {
                var expanded by remember { mutableStateOf(false) }
                Box {
                    OutlinedButton(
                        { expanded = true },
                        full.heightIn(min = 48.dp),
                        enabled = !locked,
                    ) {
                        T(value.ifEmpty { "请选择" } + "  ▾")
                    }
                    DropdownMenu(expanded, { expanded = false }) {
                        (listOf("") + i.strings("options")).forEach { v ->
                            DropdownMenuItem(
                                { T(v.ifEmpty { "清空" }) },
                                {
                                    save(v)
                                    expanded = false
                                },
                            )
                        }
                    }
                }
            }
            "日期时间" -> {
                val ctx = LocalContext.current
                Link(value.ifBlank { "选择日期及时间" }) {
                    val date = LocalDate.now()
                    DatePickerDialog(
                            ctx,
                            { _, y, m, d ->
                                val now = LocalTime.now()
                                TimePickerDialog(
                                        ctx,
                                        { _, h, min ->
                                            save(
                                                LocalDate.of(y, m + 1, d)
                                                    .atTime(h, min)
                                                    .format(
                                                        DateTimeFormatter.ofPattern(
                                                            "yyyy-MM-dd'T'HH:mm"
                                                        )
                                                    )
                                            )
                                        },
                                        now.hour,
                                        now.minute,
                                        true,
                                    )
                                    .show()
                            },
                            date.year,
                            date.monthValue - 1,
                            date.dayOfMonth,
                        )
                        .show()
                }
            }
            "图片" -> {
                val images = a.strings("value")
                var removing by remember { mutableStateOf<Int?>(null) }
                removing?.let { idx ->
                    Ask("移除这张照片？", "移除后需重新拍摄。", "移除", { removing = null }) {
                        save(JSONArray(images.filterIndexed { j, _ -> j != idx }))
                        removing = null
                    }
                }
                images.forEachIndexed { idx, raw ->
                    Line {
                        Box(Modifier.weight(1f)) { Picture(raw, vm) }
                        if (!locked) Link("移除") { removing = idx }
                    }
                }
                if (images.size < i.optInt("count"))
                    OutlinedButton(
                        { vm.camera = key },
                        full.heightIn(min = 48.dp),
                        enabled = !locked,
                    ) {
                        T("＋ 添加照片", 16, true, colors.primary)
                    }
            }
        }
    if (message.isNotEmpty()) T("⚠  $message", 14, true, colors.error)
}

object DigitTransform : androidx.compose.ui.text.input.VisualTransformation {
    override fun filter(text: AnnotatedString) =
        androidx.compose.ui.text.input.TransformedText(
            buildAnnotatedString {
                append(text)
                Regex("[0-9]+").findAll(text).forEach {
                    addStyle(SpanStyle(fontFamily = numbers), it.range.first, it.range.last + 1)
                }
            },
            androidx.compose.ui.text.input.OffsetMapping.Identity,
        )
}

@Composable
fun Picture(raw: String, vm: Session, reference: Boolean = false) {
    val image by
        produceState<android.graphics.Bitmap?>(null, raw) {
            value =
                withContext(Dispatchers.IO) {
                    runCatching {
                            val bytes =
                                if (reference) vm.api.reference(raw)
                                else Base64.decode(raw, Base64.DEFAULT)
                            BitmapFactory.decodeByteArray(
                                bytes,
                                0,
                                bytes.size,
                                BitmapFactory.Options().apply { inSampleSize = 2 },
                            )
                        }
                        .getOrNull()
                }
        }
    image?.let { Image(it.asImageBitmap(), "图片", full.heightIn(max = 230.dp)) }
        ?: T("图片暂不可用", 14, false, colors.onSurfaceVariant)
}

@Composable
fun History(vm: Session) {
    var date by remember { mutableStateOf(vm.today()) }
    var filter by remember { mutableStateOf(false) }
    var query by remember { mutableStateOf("") }
    val records =
        vm.overview.rows("records").filter {
            it.str("calendar_day") == date.toString() &&
                (!filter || it.str("status") == "异常") &&
                it.str("device").contains(query, true)
        }
    Column(Modifier.widthIn(max = 620.dp).padding(horizontal = 12.dp)) {
        Line {
            DatePicker(date) { date = it }
            T("共 ${records.size} 条", 15, false, colors.onSurfaceVariant)
        }
        Line {
            Link(if (filter) "全部" else "✓ 全部") { filter = false }
            Link(if (filter) "✓ 异常" else "异常") { filter = true }
            Input("设备号", query, modifier = Modifier.weight(1f)) { query = it }
        }
        if (records.isEmpty())
            T("当日暂无匹配记录", 16, false, colors.onSurfaceVariant, Modifier.padding(18.dp))
        LazyColumn(
            contentPadding = PaddingValues(vertical = 10.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            items(records, key = { it.optLong("id") }) { r ->
                val s = r.getJSONObject("info")
                Panel(Modifier.clickable { vm.record(r.getLong("id")) }) {
                    Line {
                        T(s.str("code") + "  " + s.str("name"), 17, true, mod = Modifier.weight(1f))
                        StateTag(r.str("status"))
                    }
                    Line {
                        T(
                            "项目 " + s.str("project") + " · " + s.str("shift"),
                            14,
                            mod = Modifier.weight(1f),
                        )
                        T(localTime(r.str("submitted"), s.str("zone"), "HH:mm") + "  ›", 16, true)
                    }
                }
            }
        }
    }
}

@Composable
fun Detail(vm: Session) {
    val d = vm.detail
    val s = d.getJSONObject("snapshot")
    val r = d.rows("revisions").first().getJSONObject("result")
    val answers = r.getJSONObject("values")
    Stack {
        Equipment(s, vm, history = true)
        Line {
            T(
                localTime(d.str("submitted"), s.str("zone")) + " · 修订 " + d.optInt("rev"),
                mod = Modifier.weight(1f),
            )
            StateTag(r.str("status"))
        }
        T("检查结果", 19, true)
        s.items()
            .filterNot { it.readonly() }
            .forEach { i ->
                val a = answers.answer(i)
                val bad = r.getJSONObject("faults").has(i.str("code"))
                Panel {
                    Line {
                        T(i.str("label"), 16, true, mod = Modifier.weight(1f))
                        T(standard(i), 14)
                    }
                    if (i.str("type") == "图片" && a.optJSONArray("value") != null)
                        a.strings("value").forEach { Picture(it, vm) }
                    else
                        T(
                            a.display().ifEmpty { "—" },
                            20,
                            true,
                            if (bad) colors.error else colors.onSurface,
                        )
                }
            }
        d.rows("findings").forEach { issue ->
            T(
                if (!issue.isNull("retired")) "更正撤销"
                else if (issue.isNull("handled_by")) "待处理" else "已处理 · " + issue.str("note"),
                15,
                true,
                amber,
            )
        }
        if (d.optBoolean("editable")) {
            T(
                "本人可在首次提交后 ${vm.user.optJSONObject("options")?.optInt("minutes",10) ?: 10} 分钟内更正",
                14,
                false,
                colors.primary,
            )
            Primary("更正记录") { vm.correct() }
        }
    }
}
