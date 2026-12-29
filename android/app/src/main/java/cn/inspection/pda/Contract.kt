package cn.inspection.pda

import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import org.json.JSONObject

typealias Obj = JSONObject

fun obj(vararg pairs: Pair<String, Any?>) = Obj().apply { for ((k, v) in pairs) put(k, v) }

fun Obj.str(key: String) = if (isNull(key)) "" else getString(key)

fun Obj.rows(key: String): List<Obj> =
    optJSONArray(key)?.let { a -> List(a.length()) { a.getJSONObject(it) } } ?: emptyList()

fun Obj.strings(key: String): List<String> =
    optJSONArray(key)?.let { a -> List(a.length()) { a.getString(it) } } ?: emptyList()

fun Obj.items() = rows("items")

fun Obj.answer(i: Obj) = optJSONObject(i.str("code")) ?: Obj()

fun Obj.readonly() = str("type") in listOf("参考图", "说明")

fun Obj.display() =
    if (has("status") && str("status").isNotBlank()) str("status") + " " + str("reason")
    else if (optJSONArray("value") != null) strings("value").joinToString("、") else str("value")

fun localTime(
    iso: String,
    zone: String = "Asia/Shanghai",
    pattern: String = "MM-dd HH:mm",
): String =
    OffsetDateTime.parse(iso)
        .atZoneSameInstant(ZoneId.of(zone.ifEmpty { "Asia/Shanghai" }))
        .format(DateTimeFormatter.ofPattern(pattern))

data class Check(val error: String = "", val fault: String = "", val filled: Boolean = false)

private val decimalPattern = Regex("-?[0-9]{1,14}([.][0-9]+)?")

fun validate(i: Obj, a: Obj): Check {
    if (i.readonly()) return Check()
    val status = a.str("status")
    if (status.isNotEmpty()) {
        if (
            !(status == "不适用" && i.optBoolean("na") ||
                status == "无法检测" && i.optBoolean("unavailable"))
        )
            return Check("状态不可用")
        return if (i.optBoolean("reason") && a.str("reason").isBlank()) Check("请填写原因")
        else Check(filled = true)
    }
    val list = a.optJSONArray("value")
    val raw = if (list == null) a.str("value") else ""
    if (list?.length() == 0 || list == null && raw.isBlank())
        return if (i.optBoolean("required")) Check("请填写此项") else Check()
    if (i.str("type") == "数值") {
        val scale = i.optInt("scale", 2)
        if (!raw.matches(decimalPattern) || raw.substringAfter('.', "").length > scale)
            return Check("请输入有效数值，最多 ${scale} 位小数")
        for (low in listOf(true, false)) {
            val bound = i.str(if (low) "low" else "high").toBigDecimalOrNull() ?: continue
            val delta = if (low) bound - raw.toBigDecimal() else raw.toBigDecimal() - bound
            val name = if (low) "下限" else "上限"
            if (delta.signum() > 0)
                return Check(
                    fault =
                        (if (low) "低于" else "高于") +
                            name +
                            " " +
                            delta.stripTrailingZeros().toPlainString() +
                            " " +
                            i.str("unit"),
                    filled = true,
                )
            if (delta.signum() == 0 && !i.optBoolean(if (low) "incLow" else "incHigh", true))
                return Check(fault = name + "不含边界值", filled = true)
        }
    }
    if (i.str("type") in listOf("单选", "多选", "下拉")) {
        val values = if (list == null) listOf(raw) else a.strings("value")
        if (!i.strings("options").containsAll(values)) return Check("选项已失效")
        if (values.any { it in i.strings("abnormal") })
            return Check(fault = "异常 · 需关注", filled = true)
    }
    return Check(filled = true)
}

fun standard(i: Obj): String {
    val lo = i.str("low")
    val hi = i.str("high")
    val l = i.optBoolean("incLow", true)
    val h = i.optBoolean("incHigh", true)
    return when {
        lo.isNotEmpty() && hi.isNotEmpty() && l && h -> "$lo–$hi"
        else ->
            listOfNotNull(
                    lo.takeIf { it.isNotEmpty() }?.let { (if (l) "≥" else ">") + it },
                    hi.takeIf { it.isNotEmpty() }?.let { (if (h) "≤" else "<") + it },
                )
                .joinToString(" 且 ")
    } + " " + i.str("unit")
}

class ScanGate {
    private var last = ""
    private var at = 0L

    fun accept(code: String, now: Long, home: Boolean): Boolean {
        if (!home || code.isBlank() || code.length > 1024 || code == last && now - at < 900)
            return false
        last = code
        at = now
        return true
    }
}

fun pendingBody(d: Obj) =
    obj(
        "data" to d.str("data"),
        "context" to d.str("context"),
        "answers" to d.getJSONObject("answers"),
        "receipt" to d.str("receipt"),
        "makeup" to d.opt("makeup"),
        "repeat" to d.opt("repeat"),
        "collected" to d.str("collected"),
    )
