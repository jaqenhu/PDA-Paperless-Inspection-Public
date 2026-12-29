package cn.inspection.pda

import java.text.Normalizer

private val units =
    mapOf(
        "mpa" to "兆帕",
        "kpa" to "千帕",
        "mm" to "毫米",
        "°c" to "摄氏度",
        "s" to "秒",
        "v" to "伏",
        "a" to "安",
        "hz" to "赫兹",
    )
private val tens = Regex("([一二两三四五六七八九]?)十([一二三四五六七八九]?)")

private fun digit(c: Char) = "零一二三四五六七八九".indexOf(c).takeIf { it >= 0 }?.toString() ?: c.toString()

fun candidate(i: Obj, heard: String): String? {
    val text = heard.trim()
    if (text.isEmpty()) return null
    if (i.str("type") != "数值") return text.takeIf { it.length <= i.optInt("length", 200) }
    if (Regex("""[0-9０-９]\s+[0-9０-９]""").containsMatchIn(text)) return null
    val unit = i.str("unit").lowercase().trim()
    var value =
        Normalizer.normalize(text, Normalizer.Form.NFKC)
            .lowercase()
            .replace(Regex("\\s+"), "")
            .replace("两", "二")
    listOfNotNull(unit, units[unit])
        .firstOrNull { it.isNotEmpty() && value.endsWith(it) }
        ?.let { value = value.dropLast(it.length) }
    val sign = if (value.startsWith("负") || value.startsWith("-")) "-" else ""
    if (sign.isNotEmpty()) value = value.drop(1)
    val parts = value.replace("点", ".").split('.')
    if (parts.size > 2 || parts.any { it.isEmpty() }) return null
    val m = tens.matchEntire(parts.first())
    val whole =
        if (m == null) parts.first().map(::digit).joinToString("")
        else
            digit(m.groupValues[1].firstOrNull() ?: '一') +
                digit(m.groupValues[2].firstOrNull() ?: '零')
    val result =
        sign + whole + (parts.getOrNull(1)?.let { "." + it.map(::digit).joinToString("") } ?: "")
    return result.takeIf {
        Regex("-?[0-9]+(\\.[0-9]+)?").matches(it) && validate(i, obj("value" to it)).error.isEmpty()
    }
}
