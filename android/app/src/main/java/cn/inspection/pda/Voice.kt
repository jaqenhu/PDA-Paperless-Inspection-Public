package cn.inspection.pda

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.media.*
import android.os.Debug
import android.os.SystemClock
import android.util.Log
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.*
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.*
import androidx.compose.ui.unit.dp
import androidx.lifecycle.*
import androidx.lifecycle.compose.LocalLifecycleOwner
import java.io.File
import java.util.concurrent.atomic.AtomicBoolean
import java.util.zip.ZipInputStream
import kotlinx.coroutines.*
import org.vosk.Model
import org.vosk.Recognizer

private object Speech {
    private var model: Model? = null

    @Synchronized
    fun load(ctx: Context): Model {
        model?.let {
            return it
        }
        val folder = File(ctx.noBackupFilesDir, "vosk-model-small-cn-0.22")
        val ready = File(folder, "ready")
        if (!ready.exists()) {
            ZipInputStream(ctx.assets.open("voice.zip").buffered()).use { zip ->
                while (true) {
                    val entry = zip.nextEntry ?: break
                    if (entry.isDirectory) continue
                    val out = File(folder, entry.name.substringAfter('/'))
                    check(out.canonicalPath.startsWith(folder.canonicalPath + File.separator))
                    out.parentFile!!.mkdirs()
                    out.outputStream().buffered().use { zip.copyTo(it) }
                }
            }
            ready.createNewFile()
        }
        return Model(folder.absolutePath).also { model = it }
    }
}

fun voiceDiagnostics(ctx: Context) {
    if (!BuildConfig.UI_FIXTURE) return
    val t = SystemClock.elapsedRealtime()
    val before = Debug.getPss()
    val m = Speech.load(ctx)
    Log.i(
        "VoiceTest",
        "loadMs=" +
            (SystemClock.elapsedRealtime() - t) +
            " pssBeforeKb=" +
            before +
            " loadedKb=" +
            Debug.getPss(),
    )
    val random = kotlin.random.Random(42)
    repeat(5) {
        val start = SystemClock.elapsedRealtime()
        val audio = ShortArray(16000) { random.nextInt(-1000, 1001).toShort() }
        val r = Recognizer(m, 16000f)
        try {
            r.acceptWaveForm(audio, audio.size)
            Log.i(
                "VoiceTest",
                "empty=" +
                    Obj(r.finalResult).str("text").isBlank() +
                    " elapsedMs=" +
                    (SystemClock.elapsedRealtime() - start) +
                    " pssKb=" +
                    Debug.getPss(),
            )
        } finally {
            r.close()
        }
    }
}

@android.annotation.SuppressLint("MissingPermission")
private suspend fun listen(ctx: Context, held: AtomicBoolean): String {
    val r = Recognizer(Speech.load(ctx), 16000f)
    try {
        val min =
            AudioRecord.getMinBufferSize(
                16000,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
            )
        check(min > 0)
        val mic =
            AudioRecord(
                MediaRecorder.AudioSource.VOICE_RECOGNITION,
                16000,
                AudioFormat.CHANNEL_IN_MONO,
                AudioFormat.ENCODING_PCM_16BIT,
                maxOf(16000, min),
            )
        try {
            val buffer = ShortArray(1600)
            val words = mutableListOf<String>()
            mic.startRecording()
            val end = SystemClock.elapsedRealtime() + 10000
            while (held.get() && SystemClock.elapsedRealtime() < end) {
                currentCoroutineContext().ensureActive()
                val n = mic.read(buffer, 0, buffer.size)
                check(n > 0)
                if (r.acceptWaveForm(buffer, n)) words.add(Obj(r.result).str("text"))
            }
            mic.stop()
            words.add(Obj(r.finalResult).str("text"))
            if (words.count { it.isNotBlank() } > 1)
                return words.filter { it.isNotBlank() }.joinToString("，")
            return words.filter { it.isNotBlank() }.joinToString(" ").trim()
        } finally {
            mic.release()
        }
    } finally {
        r.close()
    }
}

@Composable
fun VoiceInput(item: Obj, accept: (String) -> Unit) {
    val ctx = LocalContext.current
    var open by remember { mutableStateOf(false) }
    var denied by remember { mutableStateOf(false) }
    val permission =
        rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
            denied = !it
            open = true
        }
    val tint = MaterialTheme.colorScheme.primary
    IconButton(
        onClick = {
            if (
                ctx.checkSelfPermission(Manifest.permission.RECORD_AUDIO) ==
                    PackageManager.PERMISSION_GRANTED
            ) {
                denied = false
                open = true
            } else permission.launch(Manifest.permission.RECORD_AUDIO)
        }
    ) {
        Canvas(Modifier.size(24.dp).semantics { contentDescription = "语音输入" }) {
            val w = 2.dp.toPx()
            drawRoundRect(
                tint,
                Offset(8.dp.toPx(), 2.dp.toPx()),
                Size(8.dp.toPx(), 13.dp.toPx()),
                CornerRadius(w * 2, w * 2),
            )
            drawArc(tint, 0f, 180f, false, Offset(w * 2, w), Size(w * 8, w * 8), style = Stroke(w))
            drawLine(tint, Offset(w * 6, w * 9), Offset(w * 6, w * 11), w)
        }
    }
    if (!open) return
    val owner = LocalLifecycleOwner.current
    val held = remember { AtomicBoolean(false) }
    val scope = rememberCoroutineScope()
    var ready by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf(if (denied) "未授权麦克风，请手动填写" else "正在加载本机语音模型…") }
    var value by remember { mutableStateOf<String?>(null) }
    fun dismiss() {
        held.set(false)
        open = false
    }
    DisposableEffect(owner) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_PAUSE) dismiss()
        }
        owner.lifecycle.addObserver(observer)
        onDispose {
            held.set(false)
            owner.lifecycle.removeObserver(observer)
        }
    }
    LaunchedEffect(Unit) {
        if (!denied)
            try {
                withContext(Dispatchers.IO) { Speech.load(ctx) }
                ready = true
                message = "按住说话，松开后核对 · 最长 10 秒"
            } catch (e: Throwable) {
                if (e is CancellationException) throw e
                message = "无法加载模型，请手动填写"
            }
    }
    AlertDialog(
        onDismissRequest = { dismiss() },
        title = { T(item.str("label") + " · 语音输入", 19, true) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
                T(message, 15)
                value?.let { T(it + " " + item.str("unit"), 22, true, tint) }
                if (ready)
                    Box(
                        Modifier.fillMaxWidth()
                            .height(60.dp)
                            .background(tint, RoundedCornerShape(12.dp))
                            .pointerInput(Unit) {
                                detectTapGestures(
                                    onPress = {
                                        if (!busy) {
                                            busy = true
                                            value = null
                                            message = "正在听…"
                                            held.set(true)
                                            scope.launch {
                                                try {
                                                    val heard =
                                                        withContext(Dispatchers.IO) {
                                                            listen(ctx, held)
                                                        }
                                                    value = candidate(item, heard)
                                                    message =
                                                        when {
                                                            heard.isBlank() -> "没有听清，请重试或手动填写"
                                                            value == null -> "无法确认数值、单位或长度，请重试"
                                                            else -> "识别结果  " + heard + "  · 请核对后填入"
                                                        }
                                                } catch (e: Throwable) {
                                                    if (e is CancellationException) throw e
                                                    message = "录音不可用，请手动填写"
                                                } finally {
                                                    busy = false
                                                }
                                            }
                                            try {
                                                tryAwaitRelease()
                                            } finally {
                                                held.set(false)
                                                if (busy) message = "正在识别…"
                                            }
                                        }
                                    }
                                )
                            },
                        contentAlignment = Alignment.Center,
                    ) {
                        T(
                            if (busy) "识别中" else "按住说话",
                            17,
                            true,
                            MaterialTheme.colorScheme.onPrimary,
                        )
                    }
            }
        },
        dismissButton = { TextButton(onClick = { dismiss() }) { Text("手动填写") } },
        confirmButton = {
            Button(
                enabled = value != null,
                onClick = {
                    value?.let(accept)
                    dismiss()
                },
            ) {
                Text("确认填入")
            }
        },
    )
}
