#!/usr/bin/env python3
"""Run the production diagnostic limits against isolated temporary files and verify lifetime hooks."""
import argparse
from pathlib import Path
import sqlite3
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2] / 'TMessagesProj/src/main/java/org/telegram'
MSG = ROOT / 'messenger'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--javac', default='javac')
    parser.add_argument('--java', default='java')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='wg-limits-') as tmp:
        fixture = Path(tmp) / 'Limits.java'
        fixture.write_text(r"""
package org.telegram.messenger;
import java.io.*;
import java.nio.file.Files;
class Limits {
    static final long now = System.currentTimeMillis();
    static final long day = 86400000L;
    static int count;
    static void check(boolean ok) { if (!ok) throw new AssertionError(++count);count++; }
    static File file(File dir, String name, long size, long age) throws IOException {
        File f = new File(dir, name);
        try(RandomAccessFile io = new RandomAccessFile(f, "rw")) { io.setLength(size); }
        check(f.setLastModified(now-age));
        return f;
    }
    public static void main(String[] args) throws Exception {
        File dir = Files.createDirectory(new File(args[0],"logs").toPath()).toFile();
        File a = file(dir,"01_01_2026_01_02_03.txt",32,11*day);
        File keep = file(dir,"01_01_2026_01_02_03_mtproto.txt",64,20*day);
        File keep2 = file(dir,"personal.txt",32,60*day);
        File n = file(dir,"08_01_2026_01_02_03_net.txt",32,day);
        File huge = file(dir,"05_01_2026_01_02_03.txt",105L<<20,day*5);
        File[] heaps = new File[4];
        for (int i=0;i<4;i++) heaps[i]=file(dir,"01_01_2026_05_06_0"+i+".345_heap.hprof",20,(i+1)*day);
        WegramDiagnosticRetention.prune(dir, now,keep);
        check(!a.exists() && keep.exists() && keep2.exists() && n.exists() && !huge.exists());
        check(heaps[0].exists() && heaps[1].exists() && !heaps[2].exists() && !heaps[3].exists());
        File log = new File(dir,"new.txt");
        try (OutputStream stream = new WegramDiagnosticRetention.CappedLogStream(log)) {
            byte[] mb=new byte[1<<20];
            for(int j=0;j<17;j++)stream.write(mb);
            stream.write(4);
        }
        check(log.length() == (16L<<20));
        File db = file(dir,"cache4.db-wal",100,day*11);
        File foreign = file(dir,"backup.db",100,day*11);
        WegramDiagnosticRetention.pruneDatabaseCopies(dir,now);
        check(!db.exists() && foreign.exists());
        System.out.println("PASS "+count+" diagnostic file, active stream, dump and retention checks");
    }
}
""", encoding="utf-8")
        subprocess.run([args.javac, '-encoding','UTF-8','-d',tmp,str(MSG/'WegramDiagnosticRetention.java'),str(fixture)],check=True)
        subprocess.run([args.java,'-cp',tmp,'org.telegram.messenger.Limits',tmp],check=True)

    sql=(MSG/'FilePathDatabase.java').read_text(encoding='utf-8').split('public void removeFiles(',1)[1].split('static Map<',1)[0]
    db=sqlite3.connect(':memory:')
    for table in ('paths','paths_by_dialog_id'):
        statement=f'DELETE FROM {table} WHERE path = ?'
        assert statement in sql
        db.execute(f'CREATE TABLE {table}(path TEXT)')
        db.executemany(f'INSERT INTO {table} VALUES (?)', [('abc',),('xyz',)])
        db.execute(statement, ('abc',))
        assert db.execute(f'SELECT * FROM {table}').fetchall()==[('xyz',)]
    db.close()
    loader=(MSG/'FileLoader.java').read_text(encoding='utf-8')
    assert 'parentObjectReferences.evictAll()' in loader and 'new android.util.LruCache<>(512)' in loader
    assert loader.count('.remove(location, operation)')>=2 and 'uploadGeneration++' in loader
    assert 'getFileLoader().onAccountLogout()' in (MSG/'MessagesController.java').read_text(encoding='utf-8')
    assert 'UserConfig.selectedAccount' not in (MSG/'NotificationsController.java').read_text(encoding='utf-8').split('void setDialogNotificationsSettings(',1)[1].split('\n    }',1)[0]
    for name in ('WebviewActivity','ShareActivity'):
        src=(ROOT/f'ui/{name}.java').read_text(encoding='utf-8')
        assert '"botshare_" + account' in src and 'NotificationAccountIdentity.sessionKey(account)' in src
    print("PASS dual path-index SQL, account-bound transfers, game-share ownership and notification wiring")


if __name__ == '__main__':
    main()
