package org.phonedive.android;

import android.content.Context;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.security.KeyStore;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;

/** Credentials stay in application-private storage, encrypted with Android Keystore. */
final class Vault {
    private static SecretKey key() throws Exception {
        KeyStore store = KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        String alias = "phonedive-api";
        if (!store.containsAlias(alias)) {
            KeyGenerator generator = KeyGenerator.getInstance("AES", "AndroidKeyStore");
            generator.init(new KeyGenParameterSpec.Builder(alias,
                KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
            generator.generateKey();
        }
        return (SecretKey) store.getKey(alias, null);
    }

    static void save(Context context, String secret) throws Exception {save(context,"key",secret);}
    static void save(Context context, String slot, String secret) throws Exception {
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE, key());
        String iv = Base64.encodeToString(cipher.getIV(), Base64.NO_WRAP);
        String data = Base64.encodeToString(cipher.doFinal(secret.getBytes("UTF-8")), Base64.NO_WRAP);
        if (!context.getSharedPreferences("vault", 0).edit().putString(slot, iv + ":" + data).commit())
            throw new IllegalStateException("保存失败");
    }

    static final String QWEN4_35B="qwen4-35b-a3b";
    static String modelSlot(String provider) {
        switch(provider){
            case QWEN4_35B:
            case "qwen": return "qwen";
            case "deepseek": return "deepseek";
            case "terra": return "key";
            default: throw new IllegalArgumentException("Unknown model");
        }
    }
    static String modelKey(Context context, String provider) throws Exception {
        String slot=modelSlot(provider);
        String value=load(context,slot);
        // Both services are on Bailian. Never send this key to another provider.
        return value.isEmpty() && "qwen".equals(slot) ? load(context,"asr") : value;
    }

    static String load(Context context) throws Exception {return load(context,"key");}
    static String load(Context context, String slot) throws Exception {
        String value = context.getSharedPreferences("vault", 0).getString(slot, "");
        if (value.isEmpty()) return "";
        String[] parts = value.split(":", 2);
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, key(), new GCMParameterSpec(128, Base64.decode(parts[0], 0)));
        return new String(cipher.doFinal(Base64.decode(parts[1], 0)), "UTF-8");
    }
}
