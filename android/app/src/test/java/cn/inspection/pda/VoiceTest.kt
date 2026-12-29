package cn.inspection.pda

import org.junit.Assert.*
import org.junit.Test

class VoiceTest {
    @Test
    fun decimal() {
        val i = obj("type" to "数值", "unit" to "MPa", "scale" to 2, "high" to "0.60")
        assertEquals("0.52", candidate(i, "零 点 五 二 兆帕"))
        assertEquals("-12.6", candidate(i, "负十二点六"))
        assertEquals("0.71", candidate(i, "０.７１ MPa"))
        for (s in listOf("2 3", "五千帕", "0.5和0.6", "五点二点七", "不知道", "0.612", "")) assertNull(
            s,
            candidate(i, s),
        )
    }

    @Test
    fun text() {
        val i = obj("type" to "短文本", "length" to 4)
        assertEquals("气压偏高", candidate(i, "气压偏高"))
        assertNull(candidate(i, "请检查调压阀"))
    }
}
