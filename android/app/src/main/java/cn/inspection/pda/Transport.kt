package cn.inspection.pda

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.AtomicFile
import java.io.File
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.Proxy
import java.net.URL
import java.security.KeyStore
import java.security.MessageDigest
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

class Denied(val status: Int, msg: String) : Exception(msg)

class Api(val base: String) {
    private var cookie = ""

    private fun open(path: String): HttpURLConnection {
        if (BuildConfig.UI_FIXTURE) require(base == "http://127.0.0.1:8126") { "仅限测试库" }
        val url = URL(base)
        require(
            url.userInfo == null &&
                url.query == null &&
                url.ref == null &&
                url.path.isEmpty() &&
                (url.protocol == "https" ||
                    (BuildConfig.DEBUG &&
                        url.protocol == "http" &&
                        url.host in listOf("127.0.0.1", "10.0.2.2")))
        ) {
            "请输入内网 HTTPS 根地址"
        }
        require(
            InetAddress.getAllByName(url.host).all {
                it.isSiteLocalAddress ||
                    it.isLoopbackAddress ||
                    (it.address.size == 16 && it.address[0].toInt() and 254 == 252)
            }
        ) {
            "只允许内网服务"
        }
        return (URL("$base/api/v1/$path").openConnection(Proxy.NO_PROXY) as HttpURLConnection)
            .apply {
                instanceFollowRedirects = false
                useCaches = false
                connectTimeout = 5000
                readTimeout = 20000
                setRequestProperty("X-Inspection", "1")
                if (cookie.isNotBlank()) setRequestProperty("Cookie", cookie)
            }
    }

    fun request(path: String, body: Obj? = null, progress: (Int) -> Unit = {}): Obj {
        val c = open(path)
        try {
            if (body != null) {
                val bytes = body.toString().toByteArray()
                c.requestMethod = "POST"
                c.doOutput = true
                c.setRequestProperty("Content-Type", "application/json")
                c.setFixedLengthStreamingMode(bytes.size)
                c.outputStream.use { output ->
                    for (start in bytes.indices step 65536) {
                        val n = minOf(65536, bytes.size - start)
                        output.write(bytes, start, n)
                        if (bytes.size > 65536) progress((start + n) * 100 / bytes.size)
                    }
                }
            }
            val status = c.responseCode
            if (status !in 200..299) {
                val message =
                    runCatching {
                            Obj(c.errorStream.bufferedReader().use { it.readText() }).str("detail")
                        }
                        .getOrNull()
                throw Denied(status, message ?: "服务暂时不可用 ($status)")
            }
            if (path == "login")
                cookie = checkNotNull(c.getHeaderField("Set-Cookie")).substringBefore(';')
            return Obj(c.inputStream.bufferedReader().use { it.readText() })
        } finally {
            c.disconnect()
        }
    }

    fun reference(id: String): ByteArray {
        require(id.matches(Regex("[0-9a-f-]{36}")))
        val c = open("catalog/image/$id")
        return try {
            c.inputStream.use { it.readBytes() }
        } finally {
            c.disconnect()
        }
    }
}

// Private app storage only. The Keystore key is non-exportable and scoped to one identity.
class Vault(context: Context, scope: String) {
    private val alias =
        "inspection." +
            MessageDigest.getInstance("SHA-256").digest(scope.toByteArray()).joinToString("") {
                "%02x".format(it)
            }
    private val file = AtomicFile(File(context.noBackupFilesDir, alias))

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(alias, null) as? SecretKey)?.let {
            return it
        }
        return KeyGenerator.getInstance("AES", "AndroidKeyStore").run {
            init(
                KeyGenParameterSpec.Builder(
                        alias,
                        KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
                    )
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .build()
            )
            generateKey()
        }
    }

    fun write(text: String) {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key())
        val bytes = cipher.doFinal(text.toByteArray())
        val out = file.startWrite()
        try {
            out.write(cipher.iv)
            out.write(bytes)
            file.finishWrite(out)
        } catch (e: Exception) {
            file.failWrite(out)
            throw e
        }
    }

    fun read(): Obj? {
        val data =
            try {
                file.readFully()
            } catch (_: java.io.FileNotFoundException) {
                return null
            }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, data, 0, 12))
        return Obj(String(cipher.doFinal(data, 12, data.size - 12), Charsets.UTF_8))
    }

    fun clear() = file.delete()
}
