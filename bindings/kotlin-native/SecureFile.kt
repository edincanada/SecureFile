/*
 * Copyright 2026 Ed Arvelaez
 *
 * Licensed under the Apache License, Version 2.0 (the "License");
 * you may not use this file except in compliance with the License.
 * You may obtain a copy of the License at
 *
 *     http://www.apache.org/licenses/LICENSE-2.0
 *
 * Unless required by applicable law or agreed to in writing, software
 * distributed under the License is distributed on an "AS IS" BASIS,
 * WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 * See the License for the specific language governing permissions and
 * limitations under the License.
 */

@file:OptIn(kotlinx.cinterop.ExperimentalForeignApi::class)
package io.securefile.native

import io.securefile.cinterop.*
import kotlinx.cinterop.*

class SecureFileException(val code: Int, message: String) : RuntimeException(message)
class SecureFile(private val root: String, private val namespace: String) {
    init { checked(root); checked(namespace); check(sf_abi_version() == 1u) }
    private fun checked(s: String): String {
        require('\u0000' !in s) { "Embedded NUL" }
        s.encodeToByteArray(throwOnInvalidSequence = true)
        return s
    }
    private fun bytes(buffer: sf_buffer): ByteArray {
        val len = buffer.len.toLong()
        check(len in 0..(64L * 1024 * 1024))
        return if (len == 0L) ByteArray(0) else buffer.data!!.reinterpret<ByteVar>().readBytes(len.toInt())
    }
    private fun checkStatus(code: Int, error: sf_buffer) {
        if (code != 0) throw SecureFileException(code, bytes(error).decodeToString())
    }
    fun readBytes(path: String): ByteArray = memScoped {
        val out = alloc<sf_buffer>(); val error = alloc<sf_buffer>()
        out.data = null; out.len = 0u; error.data = null; error.len = 0u
        val code = sf_read(root, namespace, checked(path), out.ptr, error.ptr)
        try { checkStatus(code, error); bytes(out) }
        finally { sf_buffer_free(out.readValue()); sf_buffer_free(error.readValue()) }
    }
    fun writeBytes(path: String, data: ByteArray) = memScoped {
        val error = alloc<sf_buffer>(); error.data = null; error.len = 0u
        val p = checked(path)
        val code = if (data.isEmpty()) sf_write(root, namespace, p, null, 0u, error.ptr)
        else data.usePinned { sf_write(root, namespace, p, it.addressOf(0).reinterpret(), data.size.convert(), error.ptr) }
        try { checkStatus(code, error) } finally { sf_buffer_free(error.readValue()) }
    }
    fun readAll(path: String): String {
        val data = readBytes(path)
        return try { data.decodeToString(throwOnInvalidSequence = true) } finally { data.fill(0) }
    }
    fun writeAll(path: String, text: String) {
        val data = text.encodeToByteArray(throwOnInvalidSequence = true)
        try { writeBytes(path, data) } finally { data.fill(0) }
    }
}
