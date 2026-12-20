package studio.aipoint.mobile;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import org.json.JSONArray;

/** Device-bound, per-provider credentials. No keys or addresses in projects. */
final class ModelStore {
    private static final String ALIAS="ai-point-services";
    private final SharedPreferences prefs;
    ModelStore(Context activity){prefs=activity.getSharedPreferences("services",Context.MODE_PRIVATE);}
    int active(){return prefs.getInt("active",0);}
    private SecretKey key() throws Exception {
        KeyStore store=KeyStore.getInstance("AndroidKeyStore");
        store.load(null);
        if(store.containsAlias(ALIAS))return (SecretKey)store.getKey(ALIAS,null);
        KeyGenerator gen=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");
        gen.init(new KeyGenParameterSpec.Builder(ALIAS,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).build());
        return gen.generateKey();
    }
    String[] load(int i) throws Exception {
        String blob=prefs.getString("p"+i,null);
        if(blob==null)return new String[]{Advisor.bases[i],Advisor.models[i],""};
        String[] parts=blob.split(":");
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
        c.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(parts[0],Base64.NO_WRAP)));
        c.updateAAD(Advisor.providers[i].getBytes(StandardCharsets.UTF_8));
        JSONArray a=new JSONArray(new String(c.doFinal(Base64.decode(parts[1],Base64.NO_WRAP)),StandardCharsets.UTF_8));
        return new String[]{a.getString(0),a.getString(1),a.getString(2)};
    }
    void save(int i,String address,String model,String secret) throws Exception {
        Cipher c=Cipher.getInstance("AES/GCM/NoPadding");
        c.init(Cipher.ENCRYPT_MODE,key());
        c.updateAAD(Advisor.providers[i].getBytes(StandardCharsets.UTF_8));
        byte[] payload=new JSONArray().put(address).put(model).put(secret).toString().getBytes(StandardCharsets.UTF_8);
        String text=Base64.encodeToString(c.getIV(),Base64.NO_WRAP)+":"+Base64.encodeToString(c.doFinal(payload),Base64.NO_WRAP);
        if(!prefs.edit().putInt("active",i).putString("p"+i,text).commit())throw new java.io.IOException();
    }
    void forget(int i){prefs.edit().remove("p"+i).apply();}
}
