package cn.inspection.pda

import android.Manifest
import android.content.pm.PackageManager
import android.graphics.*
import android.util.Base64
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.*
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.*
import androidx.compose.material3.OutlinedButton
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import java.io.ByteArrayOutputStream
import java.util.concurrent.Executors

private fun compress(image: ImageProxy, limit: Int): ByteArray {
    val buffer = image.planes.first().buffer
    val bytes = ByteArray(buffer.remaining()).also { buffer.get(it) }
    val bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
    val scale = minOf(1f, 1440f / maxOf(bitmap.width, bitmap.height))
    val matrix =
        Matrix().apply {
            postScale(scale, scale)
            postRotate(image.imageInfo.rotationDegrees.toFloat())
        }
    val scaled = Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, matrix, true)
    val output = ByteArrayOutputStream()
    for (quality in listOf(84, 70, 55, 40)) {
        output.reset()
        if (scaled.compress(Bitmap.CompressFormat.JPEG, quality, output) && output.size() <= limit)
            return output.toByteArray()
    }
    error("照片超过大小限制")
}

@Composable
fun CameraPage(vm: Session) {
    val key = vm.camera ?: return
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    var granted by remember {
        mutableStateOf(
            ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
                PackageManager.PERMISSION_GRANTED
        )
    }
    val ask =
        rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) {
            granted = it
        }
    val main = ContextCompat.getMainExecutor(context)
    val executor = remember { Executors.newSingleThreadExecutor() }
    var shot by remember { mutableStateOf<ByteArray?>(null) }
    var capture by remember { mutableStateOf<ImageCapture?>(null) }
    var message by remember { mutableStateOf("") }
    var taking by remember { mutableStateOf(false) }
    val view = remember { PreviewView(context) }
    val provider = remember { ProcessCameraProvider.getInstance(context) }
    DisposableEffect(granted) {
        var active = true
        if (granted)
            provider.addListener(
                {
                    if (active)
                        try {
                            val camera = provider.get()
                            val preview =
                                Preview.Builder().build().also {
                                    it.surfaceProvider = view.surfaceProvider
                                }
                            val still =
                                ImageCapture.Builder()
                                    .setCaptureMode(ImageCapture.CAPTURE_MODE_MINIMIZE_LATENCY)
                                    .build()
                            camera.bindToLifecycle(
                                owner,
                                CameraSelector.DEFAULT_BACK_CAMERA,
                                preview,
                                still,
                            )
                            capture = still
                        } catch (_: Exception) {
                            message = "未找到可用的后置相机"
                        }
                },
                main,
            )
        onDispose {
            active = false
            if (provider.isDone) runCatching { provider.get().unbindAll() }
        }
    }
    DisposableEffect(Unit) { onDispose { executor.shutdown() } }
    Column(
        Modifier.fillMaxSize().padding(12.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        TitleBar("现场照片", { vm.camera = null })
        if (!granted) {
            Primary("允许使用相机") { ask.launch(Manifest.permission.CAMERA) }
            return@Column
        }
        if (message.isNotEmpty()) T(message, 15, true, colors.error)
        val captured = shot
        if (captured == null) {
            AndroidView({ view }, full.weight(1f))
            Primary("拍照", capture != null && !taking) {
                taking = true
                capture?.takePicture(
                    executor,
                    object : ImageCapture.OnImageCapturedCallback() {
                        override fun onCaptureSuccess(image: ImageProxy) {
                            val bytes =
                                try {
                                    runCatching {
                                            compress(
                                                image,
                                                (vm.snapshot
                                                    .items()
                                                    .find { it.str("code") == key }
                                                    ?.optInt("maxKb", 2048) ?: 2048) * 1024,
                                            )
                                        }
                                        .getOrNull()
                                } finally {
                                    image.close()
                                }
                            main.execute {
                                taking = false
                                shot = bytes
                                if (bytes == null) message = "照片过大或格式错误，请重拍"
                            }
                        }

                        override fun onError(exception: ImageCaptureException) {
                            main.execute {
                                taking = false
                                message = "拍照失败，请重试"
                            }
                        }
                    },
                )
            }
        } else {
            val bmp =
                remember(captured) { BitmapFactory.decodeByteArray(captured, 0, captured.size) }
            Image(bmp.asImageBitmap(), "预览", full.weight(1f))
            OutlinedButton({ shot = null }, full) { T("重拍") }
            Primary("使用照片") {
                val previous = vm.answers.optJSONObject(key)?.strings("value").orEmpty()
                vm.update(
                    key,
                    obj(
                        "value" to
                            org.json.JSONArray(
                                previous + Base64.encodeToString(captured, Base64.NO_WRAP)
                            )
                    ),
                )
                vm.camera = null
                vm.persist()
            }
        }
    }
}
