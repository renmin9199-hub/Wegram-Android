"""Execute the Java session, privacy, gallery and voice store methods with in-memory preferences."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram"


def block(name, prefix):
    text = (ROOT / "messenger" / (name + ".java")).read_text(encoding="utf-8")
    start = text.index(prefix)
    brace = text.index("{", start)
    depth = 0
    for token in re.finditer(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|[{}]', text[brace:], re.S):
        depth += (token[0] == "{") - (token[0] == "}")
        if depth == 0:
            return text[start:brace + token.end()]
    raise ValueError(prefix)


JAVA = r"""
import java.util.*;

class NativeAccountIsolation {
    static int checks;
    static void check(boolean yes) { if (!yes) throw new AssertionError("Failed at " + (checks + 1)); checks++; }
    @interface NonNull {}
    static class android {static class util {static class Base64 {
        static final int NO_WRAP = 2;
        static byte[] decode(String s, int mode) {return java.util.Base64.getDecoder().decode(s);}
        static String encodeToString(byte[] b, int mode) {return java.util.Base64.getEncoder().encodeToString(b);}
    }}}
    static class FileLog {static void e(Exception e){throw new AssertionError(e);}}
    static class LongSparseArray<T> extends LinkedHashMap<Long, T> {
        T valueAt(int i) {return new ArrayList<>(values()).get(i);}
    }
    static class SharedPreferences {
        final Map<String,Object> data = new HashMap<>();
        boolean contains(String k) {return data.containsKey(k);}
        String getString(String k,String d){return (String)data.getOrDefault(k,d);}
        int getInt(String k,int d){return (int)data.getOrDefault(k,d);}
        long getLong(String k,long d){return (long)data.getOrDefault(k,d);}
        boolean getBoolean(String k,boolean d){return (boolean)data.getOrDefault(k,d);}
        Editor edit(){return new Editor();}
        class Editor {
            Editor clear(){data.clear();return this;}
            Editor remove(String k){data.remove(k);return this;}
            Editor putString(String k,String v){data.put(k,v);return this;}
            Editor putInt(String k,int v){data.put(k,v);return this;}
            Editor putBoolean(String k,boolean v){data.put(k,v);return this;}
            Editor putLong(String k,long v){data.put(k,v);return this;}
            void apply(){}
        }
    }
    static class Context {
        static final int MODE_PRIVATE=0;
        Map<String, SharedPreferences> stores = new HashMap<>();
        SharedPreferences getSharedPreferences(String k,int mode){
            return stores.computeIfAbsent(k, key -> new SharedPreferences());
        }
    }
    static class ApplicationLoader {static final Context applicationContext=new Context();}
    static class WegramLocal {
        static SharedPreferences settings(String k,long uid){
            return ApplicationLoader.applicationContext.getSharedPreferences(k+"_"+uid,0);
        }
    }
    static class SharedConfig {
        static final int SAVE_TO_GALLERY_FLAG_PEER=1, SAVE_TO_GALLERY_FLAG_GROUP=2, SAVE_TO_GALLERY_FLAG_CHANNELS=4;
    }
    static class SaveToGallerySettingsHelper {
        static final String USERS_PREF_NAME="u", GROUPS_PREF_NAME="g", CHANNELS_PREF_NAME="c";
        static final long DEFAULT_VIDEO_LIMIT=1000;
        static class DialogException {long dialogId,limitVideo;boolean savePhoto,saveVideo;}
        @GALLERY@
    }
    static class TL_account {static class tmpPassword {}}
    static class User {long id; User(long id){this.id=id;}}
    static class UserConfig {
        static int getActivatedAccountsCount(){return 2;}
        static final UserConfig[] instances=new UserConfig[30];
        static UserConfig getInstance(int n){return instances[n];}
        int currentAccount,globalTtl,secretWebpagePreview;
        long autoDownloadConfigLoadTime,localDataSession=1,lastLoadingTime;
        String login;
        boolean freshLogin,ttlIsLoading;
        User currentUser;
        TL_account.tmpPassword tmpPassword;
        LongSparseArray<SaveToGallerySettingsHelper.DialogException> userSaveGalleryExceptions,groupsSaveGalleryExceptions,chanelSaveGalleryExceptions;
        Object sync=new Object(), localSettingsLock=new Object();
        UserConfig(int n){currentAccount=n;instances[n]=this;}
        void login(long id) {resetSessionState(); currentUser=new User(id);login="s"+(++localDataSession);}
        void resetSavedPassword(){}
        String getNotificationSessionId(){return login;}
        UserConfig getMessagesController(){return this;}
        @CONFIG@
    }
    static class MediaController {
        static class Document {long user_id,id;}
        Document recordingAudio; long recordingDataSession,samplesCount,recordTimeCount; int writtenFrame; short[] recordSamples;
    }
    static class MediaDataController {
        int currentAccount;
        UserConfig getUserConfig(){return UserConfig.getInstance(currentAccount);}
        @VOICE@
    }
    public static void main(String[] args) {
        final long A=9_000_000_001L,B=9_000_000_002L;
        UserConfig a=new UserConfig(0), b=new UserConfig(29);
        a.login(A); b.login(B);
        a.freshLogin=false;
        var oldA = ApplicationLoader.applicationContext.getSharedPreferences("mainconfig",0);
        var oldB = ApplicationLoader.applicationContext.getSharedPreferences("mainconfig29",0);
        oldA.edit().putString("story_privacy2","AA33").putInt("story_period",43200)
                .putBoolean("translate_button",true).putBoolean("translate_chat_button",false).apply();
        oldB.edit().putString("story_privacy2","BB44").putInt("story_period",21600).apply();
        var prefsA = WegramLocal.settings("native_settings",A);
        var prefsB = WegramLocal.settings("native_settings",B);
        prefsA.edit().putBoolean("translate_button", false).apply();
        a.migratePresentationSettings(A,a.localDataSession,prefsA);
        check("AA33".equals(prefsA.getString("story_privacy2",null)) && !prefsA.contains("story_period"));
        check(!prefsA.getBoolean("translate_button",true) && !prefsA.getBoolean("translate_chat_button",true));
        prefsA.edit().remove("story_privacy2").apply();
        a.migratePresentationSettings(A,a.localDataSession,prefsA);
        check(!prefsA.contains("story_privacy2"));
        b.migratePresentationSettings(B,b.localDataSession,prefsB);
        check(!prefsB.contains("story_privacy2") && !prefsB.contains("story_period"));
        b.freshLogin=false;
        b.migratePresentationSettings(A,a.localDataSession,prefsB);
        check(!prefsB.contains("story_privacy2"));
        b.migratePresentationSettings(B,b.localDataSession,prefsB);
        check("BB44".equals(prefsB.getString("story_privacy2",null)) && prefsB.getInt("story_period",0)==21600);
        b.freshLogin=true;
        ApplicationLoader.applicationContext.getSharedPreferences("mainconfig",0).edit().putInt("secretWebpage2",1).apply();
        check(a.getSecretWebpagePreview()==2);
        check(b.setSecretWebpagePreview(B,b.localDataSession,0));
        check(b.getSecretWebpagePreview()==0 && a.getSecretWebpagePreview()==2);
        long stale=b.localDataSession;
        check(b.setTemporaryPaymentPassword(B,stale,new TL_account.tmpPassword()));
        b.autoDownloadConfigLoadTime=123; b.globalTtl=60;
        var gallery=b.getSaveGalleryExceptions(1);
        var item = new SaveToGallerySettingsHelper.DialogException();
        item.dialogId=12345L;item.savePhoto=true;
        gallery.put(item.dialogId,item);
        b.updateSaveGalleryExceptions(1,gallery);
        check(b.getSaveGalleryExceptions(2).isEmpty());
        check(b.getSaveGalleryExceptions(4).isEmpty());
        check(a.getSaveGalleryExceptions(1).isEmpty());
        MediaDataController media=new MediaDataController();media.currentAccount=29;
        var draft = new MediaDataController.DraftVoice();
        draft.path="fixture"; draft.owner=B;draft.session=stale;draft.id=3456;
        draft.recordSamples=new short[]{0,10,-1,-10240,32767};
        media.pushDraftVoiceMessage(12,50,draft);
        var restored=media.getDraftVoice(12,50);
        check(restored!=null && restored.id==3456 && Arrays.equals(restored.recordSamples,draft.recordSamples));
        check(Objects.hash(12L,50L)==Objects.hash(13L,19L));
        check(media.getDraftVoice(13,19)==null);
        media.setDraftVoiceRegion(12,50,.3f,.5f);media.toggleDraftVoiceOnce(12,50,true);
        check(media.getDraftVoice(12,50).once && media.getDraftVoice(12,50).right==.5f);
        b.login(222);
        check(b.tmpPassword==null && b.autoDownloadConfigLoadTime==0 && b.globalTtl==0);
        check(!b.setTemporaryPaymentPassword(B,stale,new TL_account.tmpPassword()) && b.tmpPassword==null);
        check(!b.setSecretWebpagePreview(B,stale,1) && b.getSecretWebpagePreview()==2);
        check(!restored.isCurrent(29) && media.getDraftVoice(12,50)==null);
        media.pushDraftVoiceMessage(12,50,draft);
        check(media.getDraftVoice(12,50)==null);
        b.updateSaveGalleryExceptions(1,gallery);
        check(b.getSaveGalleryExceptions(1).isEmpty());
        b.login(B);
        check(!b.setTemporaryPaymentPassword(B,stale,new TL_account.tmpPassword()));
        check(media.getDraftVoice(12,50)==null);
        check(b.getSaveGalleryExceptions(1).get(12345L).savePhoto && b.getSecretWebpagePreview()==0);
        UserConfig moved=new UserConfig(10);
        moved.login(B);
        check(moved.getSaveGalleryExceptions(1).get(12345L).savePhoto && moved.getSecretWebpagePreview()==0);
        System.out.println("PASS "+checks+" native settings and voice identity checks (JVM doubles, no device or network).");
    }
}
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--java", default="java")
    parser.add_argument("--javac", help="Accepted for compatibility with the host suite")
    args = parser.parse_args()
    harness = JAVA
    for marker, name, methods in [
        ("GALLERY", "SaveToGallerySettingsHelper", [
            "public static LongSparseArray<DialogException> loadExceptions", "public static void saveExceptions",
        ]),
        ("CONFIG", "UserConfig", [
            "public long getClientUserId()", "public long getLocalDataSession", "boolean runForLocalDataSession",
            "private void resetSessionState", "public boolean setTemporaryPaymentPassword",
            "void migratePresentationSettings", "public int getSecretWebpagePreview", "public boolean setSecretWebpagePreview",
            "private LongSparseArray<SaveToGallerySettingsHelper.DialogException> loadGalleryExceptions",
            "public LongSparseArray<SaveToGallerySettingsHelper.DialogException> getSaveGalleryExceptions",
            "public void updateSaveGalleryExceptions",
        ]),
        ("VOICE", "MediaDataController", [
            "private static String voiceDraftKey", "private SharedPreferences voiceDrafts()",
            "public void setDraftVoiceRegion", "public void toggleDraftVoiceOnce", "public void pushDraftVoiceMessage",
            "public DraftVoice getDraftVoice", "public static class DraftVoice",
        ]),
    ]:
        harness = harness.replace("@" + marker + "@", "\n".join(block(name, m) for m in methods))
    assert "resetSessionState();" in block("UserConfig", "private boolean clearConfig(boolean")
    assert "clearVoiceDrafts();" in block("MediaDataController", "public void cleanup()")
    for ui in ("PrivacySettingsActivity", "ChatActivity"):
        text = (ROOT / "ui" / (ui + ".java")).read_text(encoding="utf-8")
        assert "setSecretWebpagePreview(" in text and 'putInt("secretWebpage2"' not in text
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "NativeAccountIsolation.java"
        src.write_text(harness, encoding="utf-8")
        subprocess.run([args.java, "-Dfile.encoding=UTF-8", str(src)], check=True)


if __name__ == "__main__":
    main()
