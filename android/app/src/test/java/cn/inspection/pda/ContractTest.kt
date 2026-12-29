package cn.inspection.pda

import org.junit.Assert.*
import org.junit.Test

class ContractTest {
    @Test
    fun exactNumbers() {
        val i =
            obj("type" to "数值", "required" to true, "low" to "0.40", "high" to "0.60", "scale" to 2)
        fun test(v: String) = validate(i, obj("value" to v))
        assertTrue(test("0.39").fault.isNotEmpty())
        assertTrue(test("0.40").fault.isEmpty())
        assertTrue(test("0.60").fault.isEmpty())
        assertTrue(test("0.61").fault.contains("0.01"))
        assertTrue(test("0").filled)
        assertTrue(test("0.400").error.isNotEmpty())
        assertTrue(test("abc").error.isNotEmpty())
        i.put("incHigh", false)
        assertTrue(test("0.60").fault.isNotEmpty())
    }

    @Test
    fun scanEvents() {
        val gate = ScanGate()
        assertTrue(gate.accept("Q", 1000, true))
        assertFalse(gate.accept("Q", 1050, true))
        assertFalse(gate.accept("other", 3000, false))
        assertTrue(gate.accept("Q", 4300, true))
    }

    @Test
    fun specialAndChoices() {
        val item =
            obj(
                "na" to true,
                "reason" to true,
                "type" to "多选",
                "options" to org.json.JSONArray(listOf("A", "B")),
                "abnormal" to org.json.JSONArray(listOf("B")),
            )
        assertFalse(validate(item, obj("status" to "不适用")).filled)
        assertTrue(validate(item, obj("status" to "不适用", "reason" to "未投产")).filled)
        assertTrue(
            validate(item, obj("value" to org.json.JSONArray(listOf("A", "B")))).fault.isNotEmpty()
        )
    }

    @Test
    fun stableRetry() {
        val draft =
            obj(
                "context" to "X",
                "receipt" to "uuid",
                "data" to "qr",
                "answers" to obj("n" to obj("value" to "0")),
            )
        assertEquals(pendingBody(draft).toString(), pendingBody(Obj(draft.toString())).toString())
    }
}
