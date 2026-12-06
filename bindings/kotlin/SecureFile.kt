package io.securefile.kotlin

/** Kotlin/JVM: Android (initialize bridge first), macOS and Windows. */
class SecureFile(root: String, namespace: String) {
    private val native = io.securefile.SecureFile(root, namespace)
    fun readAll(path: String): String = native.readAll(path)
    fun writeAll(path: String, text: String) = native.writeAll(path, text)
    fun readBytes(path: String): ByteArray = native.readBytes(path)
    fun writeBytes(path: String, data: ByteArray) = native.writeBytes(path, data)
}
