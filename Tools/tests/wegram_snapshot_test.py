#!/usr/bin/env python3
"""Exercise real snapshot encoding and the page's decision flow without Android or a network."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile
from xml.etree import ElementTree as ET

MAIN = Path(__file__).resolve().parents[2] / 'TMessagesProj/src/main'
JAVA = MAIN / 'java/org/telegram'


def method(source, signature):
    begin = source.index(signature)
    return source[begin:source.index('\n    }', begin) + 6]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--java', default='java')
    parser.add_argument('--javac', default='javac')
    args = parser.parse_args()
    ui = (JAVA / 'ui/WegramSyncActivity.java').read_text('utf-8')
    gate = (JAVA / 'ui/TwoStepVerificationActivity.java').read_text('utf-8')
    assert 'if (!accepted[0]) finishOperation(0)' in ui and 'if (!picked[0]) finishOperation(0)' in ui
    assert 'passwordTimeout, 30_000L' in ui and 'passwordRequest == 0' in ui
    verify = method(gate, 'private void processDone()')
    assert verify.index('response instanceof TL_account.passwordSettings') < verify.index('syncVerification.run()') < verify.index('checkSecretValues')
    assert 'syncPageVisible()' in verify and 'sync && !currentSyncSession()' in verify
    assert 'getLocalDataSession(syncOwner)' in gate and 'requestDelegate' in verify
    assert 'getPasswordSettings' not in ui and 'getNewSrpPassword' not in ui
    assert 'data.exportAsync(selected,' in ui
    assert 'new WegramSyncActivity(currentAccount)' in (JAVA / 'ui/WegramSettingsActivity.java').read_text('utf-8')
    ids = sorted(set(re.findall(r'R.string.(WgSync\w+)', ui)))
    for lang in ('values', 'values-zh', 'values-zh-rCN', 'values-zh-rTW'):
        strings = {x.attrib['name']: x.text for x in ET.parse(MAIN / 'res' / lang / 'wegram_sync.xml').getroot()}
        assert all(strings.get(key) and '@string/' not in strings[key] for key in ids)
    code = [method(ui, key) for key in (
        'private boolean active()', 'private boolean visible()', 'public void onBecomeFullyVisible()',
        'protected void onClick(', 'private void confirmAction(')]
    flags = ', '.join(f'{name}={i}' for i, name in enumerate(ids, 1))
    harness = r"""
import java.io.*;
import java.nio.file.*;
import org.telegram.messenger.WegramSnapshotFile;
class Base { public void onBecomeFullyVisible() {} }
public class Gate extends Base {
    static int checks;
    static void check(boolean ok) { if (!ok) throw new AssertionError("test "+(checks+1)); checks++; }
    interface Op { void run() throws IOException; }
    static void reject(Op op) throws Exception {
        try { op.run(); } catch(IOException good) { checks++; return; }
        throw new AssertionError("Invalid snapshot accepted");
    }
    static class R { static class string { static final int FIELDS; } }
    static class UserConfig { static int selectedAccount = 24; }
    static class UserObject { static String getUserName(Object o) { return "test"; } }
    static class TL_account {
        static class getPassword {}
        static class Password {boolean has_password; Password(boolean flag){has_password=flag;}}
    }
    static class AndroidUtilities {
        static void runOnUIThread(Runnable r) { r.run(); }
        static void runOnUIThread(Runnable r, long delay) {}
        static void cancelRunOnUIThread(Runnable r) {}
    }
    static class TwoStepVerificationActivity {
        Runnable callback;
        static boolean canHandleCurrentPassword(TL_account.Password p, boolean b) { return true; }
        TwoStepVerificationActivity(int account){ check(account == 24); }
        void verifyForSync(TL_account.Password p,long owner,long session,Runnable ok) {
            check(p.has_password && owner == 120 && session == 7); callback=ok;
        }
    }
    int currentAccount=24, selected, status, passwordRequest, classGuid, calls, sent, read;
    static final int SAVE=20, RESTORE=21;
    int[] TITLES=new int[6];
    long owner=120,session=7,liveSession=7;
    boolean isFinished, busy, checkingPassword, paused;
    Gate data=this;
    Runnable verifiedAction, accept, passwordTimeout=()->{};
    TwoStepVerificationActivity gate;
    Gate getUserConfig(){return this;}
    Object getCurrentUser(){return this;}
    long getLocalDataSession(long id){return id==120?liveSession:0;}
    boolean isActive(){return true;}
    boolean isPaused(){return paused;}
    Object getParentActivity(){return this;}
    Gate getParentLayout(){return this;}
    Object getLastFragment(){return this;}
    static class UItem {int id; boolean checked; UItem(int i){id=i;} }
    static class View {int tag; Integer getTag(){return tag;} }
    static class TextCheckCell extends View {void setChecked(boolean value){}}
    void confirm(int t,String text,int button,Runnable run){accept=run;}
    boolean presentFragment(TwoStepVerificationActivity page){gate=page;return true;}
    void finishOperation(int code){status=code;busy=false;}
    void refresh(){}
    String t(int id){return "#"+id;}
    String list(int mask){return ""+mask;}
    void exportSelected(){sent++;}
    void listSnapshots(){read++;}
    Gate getConnectionsManager(){return this;}
    interface Callback { void run(Object answer,Object error); }
    Callback callback;
    int sendRequest(TL_account.getPassword req,Callback cb){callback=cb;return ++calls;}
    void bindRequestToGuid(int req,int guid){}
    void tap(int id){TextCheckCell view=new TextCheckCell();view.tag=id;onClick(new UItem(id),view,0,0,0);}
    METHOD_BODIES
    public static void main(String[] args) throws Exception {
        File cache = new File(args[0]);
        File f=WegramSnapshotFile.createStagingFile(cache);
        String text="{\"owner\":\"120\",\"value\":\"备注☁\"}";
        WegramSnapshotFile.write(f,120,text);
        check(WegramSnapshotFile.read(f,120).equals(text));
        reject(()->WegramSnapshotFile.read(f,121));
        reject(()->WegramSnapshotFile.write(f,0,text));
        reject(()->WegramSnapshotFile.write(f,120,""));
        byte[] good=Files.readAllBytes(f.toPath());
        for(int position:new int[]{0,8,16,20,good.length-1}) {
            byte[] damaged=good.clone();damaged[position]^=1;
            Files.write(f.toPath(), damaged);
            reject(()->WegramSnapshotFile.read(f,120));
        }
        Files.write(f.toPath(), good);
        try(RandomAccessFile tmp = new RandomAccessFile(f,"rw")){
            tmp.setLength(good.length-1);reject(()->WegramSnapshotFile.read(f,120));
            tmp.setLength(WegramSnapshotFile.MAX_BYTES+1);reject(()->WegramSnapshotFile.read(f,120));
        }
        reject(()->WegramSnapshotFile.write(f,120,"x".repeat(WegramSnapshotFile.MAX_BYTES)));
        File keep=WegramSnapshotFile.createStagingFile(cache);
        File other=new File(keep.getParentFile(),"manual.wgsnap");
        check(other.createNewFile() && other.setLastModified(1000) && f.setLastModified(1000));
        WegramSnapshotFile.cleanup(cache);
        check(!f.exists() && keep.exists() && other.exists());
        for(int mode:new int[]{SAVE,RESTORE}) {
            Gate g = new Gate();
            g.tap(mode);check(!g.busy && g.callback==null);
            g.tap(1);g.tap(mode);g.tap(mode);check(g.calls==1);
            g.callback.run(null,new Object());check(!g.busy && g.accept==null);
            g.tap(mode);g.callback.run(new TL_account.Password(false),null);
            check(g.accept!=null && g.sent+g.read==0 && g.gate==null);
            g.accept.run();check(mode==SAVE?g.sent==1:g.read==1);
            for(int outcome=0;outcome<5;outcome++) {
                g=new Gate();g.tap(5);g.tap(mode);g.callback.run(new TL_account.Password(true),null);
                check(g.gate==null);g.accept.run();check(g.gate!=null && g.sent+g.read==0);
                if(outcome==1)g.liveSession++;
                if(outcome==2)UserConfig.selectedAccount=3;
                if(outcome!=3)g.gate.callback.run();
                if(outcome==4)g.paused=true;
                g.onBecomeFullyVisible();g.onBecomeFullyVisible();
                check(g.sent+g.read==(outcome==0?1:0));
                UserConfig.selectedAccount=24;
            }
            g=new Gate();g.tap(6);g.tap(mode);g.liveSession++;g.callback.run(new TL_account.Password(false),null);
            check(g.accept==null && !g.busy);
        }
        System.out.println("PASS "+checks+" snapshot integrity, selection, consent, login reuse and verification cases (host fakes)");
    }
}
""".replace('FIELDS', flags).replace('METHOD_BODIES', '\n'.join(code))
    with tempfile.TemporaryDirectory(prefix='wegram-snapshot-') as tmp:
        unit = Path(tmp) / 'Gate.java'
        unit.write_text(harness, 'utf-8')
        subprocess.run([args.javac, '-encoding', 'UTF-8', '-d', tmp, str(JAVA / 'messenger/WegramSnapshotFile.java'), str(unit)], check=True)
        subprocess.run([args.java, '-cp', tmp, 'Gate', tmp], check=True)


if __name__ == '__main__':
    main()
