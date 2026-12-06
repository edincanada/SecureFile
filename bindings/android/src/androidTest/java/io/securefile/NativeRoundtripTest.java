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
import androidx.test.platform.app.InstrumentationRegistry;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import org.junit.Test;
import org.junit.runner.RunWith;
import java.io.File;
import java.io.RandomAccessFile;
import java.util.UUID;
import static org.junit.Assert.*;

@RunWith(AndroidJUnit4.class)
public class NativeRoundtripTest {
    @Test public void actualKeystoreRoundtripAndTamper() throws Exception {
        Context context = InstrumentationRegistry.getInstrumentation().getTargetContext();
        AndroidKeyStoreBridge.initialize(context);
        File root = new File(context.getNoBackupFilesDir(), "test-" + UUID.randomUUID());
        assertTrue(root.mkdir());
        File file = new File(root, "a.enc");
        String ns = "io.securefile.android.integration";
        try {
            SecureFile lib = new SecureFile(root.getAbsolutePath(), ns);
            lib.writeAll("a.enc", "secret 世界");
            assertEquals("secret 世界", new SecureFile(root.getAbsolutePath(), ns).readAll("a.enc"));
            try (RandomAccessFile raw = new RandomAccessFile(file,"rw")) {
                long last = raw.length() - 1; raw.seek(last); int old = raw.read();
                raw.seek(last); raw.write(old ^ 1);
            }
            try { lib.readAll("a.enc"); fail("Tampering accepted"); }
            catch (SecureFileException expected) { assertTrue(expected.getMessage().startsWith("[4]")); }
        } finally { file.delete(); root.delete(); }
    }
}
