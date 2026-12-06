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
