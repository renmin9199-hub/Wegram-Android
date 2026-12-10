#!/usr/bin/env python3
"""Test live-location restart hints and native-storage wiring without an Android device."""

import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile


HARNESS = """package org.telegram.messenger;

public class LiveLocationMarkerTest {
    private static void check(boolean ok, String scenario) {
        if (!ok) throw new AssertionError(scenario);
    }

    public static void main(String[] args) {
        LiveLocationMarker legacy = LiveLocationMarker.forSession(null, "old-session");
        check(!legacy.isKnownEmpty() && !legacy.mayHaveRows(), "legacy data is unknown without forcing a restart open");
        LiveLocationMarker deferred = LiveLocationMarker.decode(legacy.requestStop().encode());
        check(deferred.stopRequested() && !deferred.mayHaveRows(), "stop all survives restart without opening legacy accounts");
        LiveLocationMarker discovered = LiveLocationMarker.decode(deferred.withRows(true).encode());
        check(discovered.stopRequested() && discovered.mayHaveRows(), "ordinary activation discovers stored shares and retains stop");
        check(discovered.withRows(true).stopRequested(), "partial deletion retains a pending stop");
        LiveLocationMarker cleared = LiveLocationMarker.decode(discovered.withRows(false).encode());
        check(!cleared.stopRequested() && cleared.isKnownEmpty(), "a verified empty database completes the deferred stop");

        LiveLocationMarker active = legacy.withRows(true);
        check(LiveLocationMarker.decode(active.encode()).mayHaveRows(), "confirmed shares can be recovered after restart");
        LiveLocationMarker replacement = LiveLocationMarker.forSession(discovered.encode(), "new-session");
        check(!replacement.mayHaveRows() && !replacement.stopRequested() && !replacement.isKnownEmpty(),
                "slot reuse discards both restart hint and deferred stop");
        check(LiveLocationMarker.decode("bad:5") == null && LiveLocationMarker.decode("bad:9") == null,
                "invalid flags cannot trigger recovery");
        System.out.println("PASS live location restart hint and deferred stop lifecycle");
    }
}
"""


def section(source, start, end):
    return source.split(start, 1)[1].split(end, 1)[0]


def verify_wiring(root):
    def read(path):
        return (root / path).read_text(encoding='utf-8')

    controller = read('messenger/LocationController.java')
    assert 'android.database.sqlite' not in controller
    assert 'cache4.db' not in controller and 'hasStoredSharingLocations' not in controller
    restore = section(controller, 'private static void restoreStoredSharingLocations()', 'public static void stopAllLocationSharings')
    assert restore.index('marker.mayHaveRows()') < restore.index('SharingSession.forAccount(account)')
    assert 'session.isCurrent() && readMarker(account, session).mayHaveRows()' in restore
    save = section(controller, 'private void saveSharingLocation(final SharingLocationInfo info, final int remove,',
                   'public void removeSharingLocation')
    assert save.index('recordStoredRows(session, generation, true)') < save.index('REPLACE INTO sharing_locations')
    assert save.index('DELETE FROM sharing_locations') < save.index('recordStoredRows(session, generation, false)')
    stop = section(controller, 'private boolean stopIfRequested()', 'public void setMapLocation')
    assert stop.index('!sharingLocationsLoaded') < stop.index('saveSharingLocation(null, 2, session, generation)')
    assert '!canSendStop(currentAccount)' in stop and 'cancelRequest' in controller
    assert 'stopIfRequested() || pendingStop != null' in controller
    for consumer in ('messenger/StopLiveLocationReceiver.java', 'ui/Components/FragmentContextView.java',
                     'ui/Components/SharingLocationsAlert.java'):
        assert 'LocationController.stopAllLocationSharings(' in read(consumer), consumer
    print('PASS one native SQLite owner, durable marker ordering and centralized stop-all wiring')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--java-home', type=Path)
    args = parser.parse_args()
    javac = str(args.java_home / 'bin/javac') if args.java_home else shutil.which('javac')
    java = str(args.java_home / 'bin/java') if args.java_home else shutil.which('java')
    if not javac or not java:
        parser.error('Provide --java-home or add the JDK to PATH')
    root = Path(__file__).resolve().parents[2] / 'TMessagesProj/src/main/java/org/telegram'
    with tempfile.TemporaryDirectory(prefix='wegram-live-location-') as temp:
        work = Path(temp)
        harness = work / 'LiveLocationMarkerTest.java'
        harness.write_text(HARNESS, encoding='utf-8')
        subprocess.run([javac, '-encoding', 'UTF-8', '-d', str(work),
                        str(root / 'messenger/LiveLocationMarker.java'), str(harness)], check=True)
        subprocess.run([java, '-cp', str(work), 'org.telegram.messenger.LiveLocationMarkerTest'], check=True)
    verify_wiring(root)


if __name__ == '__main__':
    main()
