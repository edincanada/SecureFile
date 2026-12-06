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

package io.securefile.kotlin

/** Kotlin/JVM: Android (initialize bridge first), macOS and Windows. */
class SecureFile(root: String, namespace: String) {
    private val native = io.securefile.SecureFile(root, namespace)
    fun readAll(path: String): String = native.readAll(path)
    fun writeAll(path: String, text: String) = native.writeAll(path, text)
    fun readBytes(path: String): ByteArray = native.readBytes(path)
    fun writeBytes(path: String, data: ByteArray) = native.writeBytes(path, data)
}
