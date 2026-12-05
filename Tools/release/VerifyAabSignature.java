import java.io.InputStream;
import java.nio.file.Path;
import java.security.CodeSigner;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.Locale;
import java.util.jar.JarFile;

/** Authenticates each App Bundle payload member to one explicitly pinned JAR signer. */
public final class VerifyAabSignature {
    public static void main(String[] args) throws Exception {
        var expected = args[1];
        var manifestVerified = false;
        var signedMembers = 0;
        try (var bundle = new JarFile(Path.of(args[0]).toFile(), true)) {
            if (bundle.getManifest() == null) throw new IllegalStateException("Missing JAR manifest");
            var members = bundle.entries();
            var buffer = new byte[65536];
            while (members.hasMoreElements()) {
                var entry = members.nextElement();
                var name = entry.getName();
                if (entry.isDirectory() || name.toUpperCase(Locale.ROOT)
                        .matches("META-INF/(?:MANIFEST\\.MF|[^/]+\\.(?:SF|RSA|DSA|EC))")) continue;
                // Reading to EOF makes JarFile verify the entry digest and JAR signature.
                try (InputStream input = bundle.getInputStream(entry)) {
                    while (input.read(buffer) != -1) { }
                }
                CodeSigner[] signers = entry.getCodeSigners();
                if (signers == null || signers.length != 1) {
                    throw new IllegalStateException("Unexpected signer count for " + name);
                }
                var cert = signers[0].getSignerCertPath().getCertificates().get(0);
                var actual = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(cert.getEncoded()));
                if (!expected.equals(actual)) throw new IllegalStateException("Unexpected AAB signing certificate");
                manifestVerified |= name.equals("base/manifest/AndroidManifest.xml");
                signedMembers++;
            }
        }
        if (!manifestVerified || signedMembers < 1) throw new IllegalStateException("Base manifest is not signed");
        System.out.println(signedMembers);
    }
}
