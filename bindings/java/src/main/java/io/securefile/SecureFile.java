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

package io.securefile;
import java.nio.ByteBuffer;
import java.nio.CharBuffer;
import java.nio.charset.CharacterCodingException;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.Objects;

/** Immutable instance; safe to call from multiple threads. Root must be private and exist. */
public final class SecureFile {
    static { System.loadLibrary("securefile"); }
    private final String root, namespace;
    public SecureFile(String root, String namespace) {
        this.root = checked(root);
        this.namespace = checked(namespace);
    }
    private static String checked(String s) {
        Objects.requireNonNull(s);
        if (s.indexOf('\0') >= 0 || !StandardCharsets.UTF_8.newEncoder().canEncode(s))
            throw new IllegalArgumentException("Invalid Unicode or embedded NUL");
        return s;
    }
    public byte[] readBytes(String path) { return nativeRead(root, namespace, checked(path)); }
    public void writeBytes(String path, byte[] bytes) { nativeWrite(root, namespace, checked(path), Objects.requireNonNull(bytes)); }
    public String readAll(String path) {
        byte[] bytes = readBytes(path);
        try { return StandardCharsets.UTF_8.newDecoder().decode(ByteBuffer.wrap(bytes)).toString(); }
        catch (CharacterCodingException e) { throw new SecureFileException("[7] plaintext is not UTF-8"); }
        finally { Arrays.fill(bytes, (byte)0); }
    }
    public void writeAll(String path, String text) {
        byte[] bytes = null;
        ByteBuffer buffer = null;
        try {
            buffer = StandardCharsets.UTF_8.newEncoder().encode(CharBuffer.wrap(text));
            bytes = new byte[buffer.remaining()]; buffer.get(bytes);
            writeBytes(path, bytes);
        } catch (CharacterCodingException e) { throw new IllegalArgumentException("Invalid Unicode", e); }
        finally {
            if (bytes != null) Arrays.fill(bytes, (byte)0);
            if (buffer != null && buffer.hasArray()) Arrays.fill(buffer.array(), (byte)0);
        }
    }
    private static native byte[] nativeRead(String root, String namespace, String path);
    private static native void nativeWrite(String root, String namespace, String path, byte[] data);
}
