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

import android.content.Context;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import java.io.File;
import java.io.RandomAccessFile;
import java.nio.channels.FileLock;
import java.security.KeyStore;
import java.util.Arrays;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** Install once per process before using the Rust library, including from C++ or C#. */
public final class AndroidKeyStoreBridge {
    static { System.loadLibrary("securefile"); }
    private static File lockFile;
    private AndroidKeyStoreBridge() {}
    public static synchronized void initialize(Context context) {
        if (context == null) throw new NullPointerException("context");
        File dir = context.getNoBackupFilesDir();
        if (!dir.isDirectory() && !dir.mkdirs() && !dir.isDirectory())
            throw new IllegalStateException("Cannot create no-backup directory");
        File proposed = new File(dir, "securefile-keystore-v1.lock");
        if (lockFile != null && !lockFile.equals(proposed))
            throw new IllegalStateException("SecureFile already initialized for another storage context");
        lockFile = proposed;
        nativeInit();
    }
    private static native void nativeInit();

    // Synchronization handles JVM threads; the OS file lock handles normal app multiprocess use.
    // All processes must initialize with the same application storage context.
    private static synchronized SecretKey getKey(String namespace, boolean create) throws Exception {
        if (lockFile == null) throw new IllegalStateException("SecureFile not initialized");
        String alias = "io.securefile.v1." + namespace;
        try (RandomAccessFile file = new RandomAccessFile(lockFile, "rw"); FileLock ignored = file.getChannel().lock()) {
            KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
            ks.load(null);
            java.security.Key existing = ks.getKey(alias, null);
            if (existing instanceof SecretKey) return (SecretKey) existing;
            if (existing != null || ks.containsAlias(alias) || !create)
                throw new java.security.KeyStoreException("Wrapping key missing or invalid");
            KeyGenerator generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore");
            generator.init(new KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setKeySize(256).setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setRandomizedEncryptionRequired(true).build());
            return generator.generateKey();
        }
    }
    // Called by Rust using a cached global class reference, including attached native threads.
    private static byte[] wrap(String namespace, byte[] aad, byte[] key) throws Exception {
        try {
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.ENCRYPT_MODE, getKey(namespace, true));
            byte[] nonce = cipher.getIV();
            if (nonce.length != 12) throw new java.security.GeneralSecurityException("Unexpected GCM IV length");
            cipher.updateAAD(aad);
            byte[] body = cipher.doFinal(key);
            byte[] wrapped = Arrays.copyOf(nonce, nonce.length + body.length);
            System.arraycopy(body, 0, wrapped, nonce.length, body.length);
            return wrapped;
        } finally { Arrays.fill(key, (byte)0); }
    }
    private static byte[] unwrap(String namespace, byte[] aad, byte[] wrapped) throws Exception {
        if (wrapped.length != 60) throw new java.security.GeneralSecurityException("Invalid wrapped key length");
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, getKey(namespace, false), new GCMParameterSpec(128, wrapped, 0, 12));
        cipher.updateAAD(aad);
        return cipher.doFinal(wrapped, 12, wrapped.length - 12);
    }
}
