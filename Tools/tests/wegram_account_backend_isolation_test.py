#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check the production backend guard and run the actual Java metadata reader on local fixtures."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


TESTS = Path(__file__).resolve().parent
PROJECT = TESTS.parents[1] / "TMessagesProj"
NATIVE = PROJECT / "jni/tgnet"


def source_block(source, signature):
    start = source.index(signature)
    depth = 0
    for index in range(source.index("{", start), len(source)):
        depth += (source[index] == "{") - (source[index] == "}")
        if depth == 0:
            return source[start:index + 1]
    raise AssertionError(f"Unclosed declaration: {signature}")


def verify_native_wiring():
    header = (NATIVE / "ConnectionsManager.h").read_text(encoding="utf-8")
    manager = (NATIVE / "ConnectionsManager.cpp").read_text(encoding="utf-8")
    config = (NATIVE / "Config.cpp").read_text(encoding="utf-8")
    wrapper = (PROJECT / "jni/TgNetWrapper.cpp").read_text(encoding="utf-8")
    assert "static constexpr bool testBackend = false;" in header
    load = source_block(manager, "void ConnectionsManager::loadConfig(")
    assert (
        load.index("storedTestBackend != testBackend")
        < load.index("hasUnverifiedAccountBackend()")
        < load.index("backgroundConnectionAllowed.store(false)")
        < load.index("return;")
        < load.index("WEGRAM_PRODUCTION_BACKEND_ONLY_V1")
        < load.index("initEngine()")
        < load.index("new Datacenter")
        < load.index("initDatacenters()")
    )
    assert "if constexpr (!testBackend)" in load
    read_config = source_block(manager, "void ConnectionsManager::init(")
    assert read_config.index("loadConfig()") < read_config.index("pthread_create(")
    assert "initEngine()" not in read_config
    assert read_config.index("!config->hasUnverifiedAccountBackend()") < read_config.index("getDatacenterWithId(")
    for name in ("setRegId", "setSystemLangCode"):
        update = source_block(manager, f"void ConnectionsManager::{name}(")
        assert update.index("hasUnverifiedAccountBackend()") < update.index("updateDcSettings(")
    assert "allowed && config != nullptr && config->hasUnverifiedAccountBackend()" in source_block(
        manager, "void ConnectionsManager::setBackgroundConnectionAllowed("
    )
    switch = source_block(manager, "void ConnectionsManager::switchBackend(")
    body = switch.split("{", 1)[1].rsplit("}", 1)[0]
    assert not "".join(line.strip() for line in body.splitlines() if not line.strip().startswith("//"))
    assert "getInstance(" not in source_block(wrapper, "void switchBackend(")
    assert "getInstance(" not in source_block(wrapper, "jint isTestBackend(")

    open_config = source_block(config, "Config::Config(")
    assert open_config.index("primary == opposite") < open_config.index("backup == expected") < open_config.index("rename(")
    assert "preserveOppositeAccountBackup = backup == opposite && verifiedAccountConfig;" in open_config
    write = source_block(config, "void Config::writeConfig(")
    assert write.index("if (unverifiedAccountBackend") < write.index("isolateOtherBackendBackup(backupPath)")
    assert write.index("isolateOtherBackendBackup(backupPath)") < write.index("remove(backupPath.c_str())")
    assert write.index("mkstemp(") < write.index("fsync(fd)") < write.index("rename(pendingPath.c_str(), configPath.c_str())")


FIXTURE = """
import java.io.*;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.file.*;
import java.util.Objects;

public final class BackendMetadataFixture {
    static final Object[] Instance = new Object[30];
    static Path files;
    static boolean testBuild;
    static int native_isTestBackend(int account) { return testBuild ? 1 : 0; }
    static final class ApplicationLoader {
        static File getFilesDirFixed() { return files.toFile(); }
    }

__ACTUAL_READER__

    static final byte[] ABSENT = null;
    static final byte[] MALFORMED = {0, 1};
    static byte[] header(int version, boolean test) {
        return ByteBuffer.allocate(12).order(ByteOrder.LITTLE_ENDIAN)
                .putInt(8).putInt(version).putInt(test ? 0x997275b5 : 0xbc799737).array();
    }
    static void write(Path folder, String name, byte[] data) throws IOException {
        Path path = folder.resolve(name);
        if (data == null) Files.deleteIfExists(path);
        else Files.write(path, data);
    }
    static void expect(int account, byte[] primary, byte[] backup, Boolean expected, String scenario) throws IOException {
        Path folder = account == 0 ? files : files.resolve("account" + account);
        Files.createDirectories(folder);
        write(folder, "tgnet.dat", primary);
        write(folder, "tgnet.dat.bak", backup);
        if (!Objects.equals(expected, getAccountTestBackend(account))) {
            throw new AssertionError(scenario + " failed for " + (testBuild ? "test" : "production"));
        }
        if (!java.util.Arrays.equals(primary, read(folder.resolve("tgnet.dat")))
                || !java.util.Arrays.equals(backup, read(folder.resolve("tgnet.dat.bak")))) {
            throw new AssertionError("read-only metadata lookup changed the input");
        }
    }
    static byte[] read(Path file) throws IOException {
        return Files.exists(file) ? Files.readAllBytes(file) : null;
    }
    public static void main(String[] args) throws IOException {
        files = Path.of(args[0]);
        for (boolean binary : new boolean[]{false, true}) {
            testBuild = binary;
            byte[] matching = header(5, binary), opposite = header(5, !binary);
            expect(0, ABSENT, ABSENT, null, "fresh metadata");
            expect(0, matching, ABSENT, binary, "matching primary");
            expect(0, matching, matching, binary, "ordinary matching backup");
            expect(0, MALFORMED, matching, binary, "matching backup recovers malformed primary");
            expect(0, ABSENT, matching, binary, "matching backup recovers absent primary");
            expect(0, matching, MALFORMED, binary, "malformed backup leaves matching primary");
            expect(0, matching, opposite, binary, "opposite backup leaves matching primary");
            expect(0, opposite, matching, null, "opposite primary cannot be overridden with a backup");
            expect(0, opposite, ABSENT, null, "opposite primary blocked");
            expect(0, ABSENT, opposite, null, "opposite backup alone blocked");
            expect(0, matching, header(6, binary), null, "unverified newer backup blocked");
            expect(1, opposite, opposite, null, "separate account mismatch");
            expect(0, matching, ABSENT, binary, "another account cannot alter the primary account");
        }
        System.out.println("PASS 26 real-file metadata cases across production and isolated test modes");
    }
}
"""


def verify_java_reader(jdk):
    source = (PROJECT / "src/main/java/org/telegram/tgnet/ConnectionsManager.java").read_text(encoding="utf-8")
    actual = "\n".join(source_block(source, signature) for signature in (
        "private enum StoredBackend", "public static Boolean getAccountTestBackend(",
        "private static StoredBackend readTestBackend(",
    ))
    with tempfile.TemporaryDirectory(prefix="wegram-backend-metadata-") as folder:
        directory = Path(folder)
        fixture = directory / "BackendMetadataFixture.java"
        fixture.write_text(FIXTURE.replace("__ACTUAL_READER__", actual), encoding="utf-8")
        subprocess.run([jdk / "bin/javac", "-encoding", "UTF-8", "-d", directory, fixture], check=True)
        subprocess.run([jdk / "bin/java", "-cp", directory, "BackendMetadataFixture", directory / "accounts"], check=True)


def verify_native_config(clang, node):
    fixture = (TESTS / "WegramAccountBackendNativeFixture.cpp.in").read_text(encoding="utf-8")
    manager = (NATIVE / "ConnectionsManager.cpp").read_text(encoding="utf-8")
    actual = "\n".join(source_block(manager, signature) for signature in (
        "void ConnectionsManager::loadConfig(", "void ConnectionsManager::switchBackend(",
        "Datacenter *ConnectionsManager::getDatacenterWithId(",
    ))
    with tempfile.TemporaryDirectory(prefix="wegram-native-backend-") as folder:
        directory = Path(folder)
        for file in ("Config.cpp", "Config.h"):
            shutil.copyfile(NATIVE / file, directory / file)
        # The fixture provides narrow host replacements before the real source includes these headers.
        for file in ("sys/stat.h", "unistd.h", "errno.h", "cstdio", "cstdlib", "string", "NativeByteBuffer.h",
                     "ConnectionsManager.h", "BuffersStorage.h", "FileLog.h"):
            stub = directory / file
            stub.parent.mkdir(parents=True, exist_ok=True)
            stub.touch()
        outcomes = []
        for mode in ("false", "true"):
            source = directory / "fixture.cpp"
            source.write_text(fixture.replace("__ACTUAL_METHODS__", actual).replace("__FIXED_BACKEND__", mode), encoding="utf-8")
            wasm = directory / f"backend-{mode}.wasm"
            subprocess.run([
                clang, "--target=wasm32-unknown-unknown", "-std=c++17", "-O1", "-nostdlib", "-fno-builtin",
                "-fno-rtti", "-fno-exceptions", "-fno-threadsafe-statics", "-I", directory, source,
                "-Wl,--no-entry", "-Wl,--export=startAccount", "-Wl,--export=saveAccount", "-Wl,--export-memory",
                "-Wl,--allow-undefined", "-o", wasm,
            ], check=True)
            outcomes.append(wasm)
        subprocess.run([node, TESTS / "WegramAccountBackendNativeFixture.mjs", *outcomes], check=True)


def find_native_compiler():
    if not shutil.which("node"):
        return None
    if shutil.which("wasm-ld"):
        compiler = shutil.which("clang++")
        if compiler:
            return Path(compiler)
    for name in ("ANDROID_SDK_ROOT", "ANDROID_HOME"):
        if sdk := os.environ.get(name):
            candidates = sorted(Path(sdk).glob("ndk/*/toolchains/llvm/prebuilt/*/bin/clang++*"), reverse=True)
            for compiler in candidates:
                if compiler.name in {"clang++", "clang++.exe"} and compiler.is_file():
                    linker = "wasm-ld.exe" if compiler.suffix == ".exe" else "wasm-ld"
                    if compiler.with_name(linker).is_file():
                        return compiler
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    parser.add_argument("--clang", type=Path, default=find_native_compiler(), help="Local clang++ with wasm32 support")
    parser.add_argument("--node", default="node", help="Node.js executable for the optional native fixture")
    args = parser.parse_args()
    verify_native_wiring()
    print("PASS native startup ordering, backend policy and inert JNI switch assertions", flush=True)
    verify_java_reader(args.jdk)
    if args.clang:
        verify_native_config(args.clang, args.node)
    else:
        print("PARTIAL native execution: use --clang with a WebAssembly compiler and Node.js")


if __name__ == "__main__":
    main()
