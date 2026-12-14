// SPDX-License-Identifier: GPL-2.0-or-later
// The native subject uses the real host files through these small POSIX shims.
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const primary = "tgnet.dat";
const backup = primary + ".bak";
const isolated = backup + ".other-backend";
const names = new Set([primary, backup, isolated]);
const temporaryName = /^tgnet\.dat(?:\.tmp|\.bak\.other-backend)\.\d{6}$/;
const yes = 0x997275b5;
const no = 0xbc799737;

function stored(test, value, { version = 5, auth = false } = {}) {
    const payload = [version, test ? yes : no];
    if (version >= 3) payload.push(no);
    if (version >= 4) payload.push(0);
    payload.push(auth ? yes : no);
    if (auth) {
        payload.push(1, 0, 0, 1, 0);
        if (version >= 2) payload.push(no);
        if (version >= 5) payload.push(0);
        payload.push(0, 1);
    }
    payload.push(value);
    const bytes = Buffer.alloc(4 * (payload.length + 1));
    bytes.writeUInt32LE(payload.length * 4);
    for (const [index, field] of payload.entries()) bytes.writeUInt32LE(field, 4 * (index + 1));
    return bytes;
}

async function withConfig(module, initial, faults, test) {
    const folder = fs.mkdtempSync(path.join(os.tmpdir(), "wegram-native-config-"));
    const descriptors = new Map();
    let memory;
    let lastError = 0;
    let primaryReads = 0;
    let tempId = 0;
    const get = (name) => fs.existsSync(path.join(folder, name)) ? fs.readFileSync(path.join(folder, name)) : null;
    const text = (pointer) => {
        const bytes = Buffer.from(memory.buffer);
        return bytes.toString("utf8", pointer, bytes.indexOf(0, pointer));
    };
    const file = (pointer) => {
        const name = text(pointer);
        assert(names.has(name) || temporaryName.test(name), "fixture must stay inside its account directory");
        return path.join(folder, name);
    };
    const operation = (run, failure = -1) => {
        try {
            return run();
        } catch (error) {
            if (!error.code || error.code.startsWith("ERR_")) throw error;
            lastError = error.code === "ENOENT" ? 2 : 5;
            return failure;
        }
    };
    const closeFile = (fd) => operation(() => { fs.closeSync(fd); descriptors.delete(fd); return 0; });
    const env = {
        hostErrno: () => lastError,
        mkstemp: (pointer) => operation(() => {
            const template = text(pointer);
            assert(template === primary + ".tmp.XXXXXX" || template === isolated + ".XXXXXX");
            const name = template.slice(0, -6) + String(++tempId).padStart(6, "0");
            const fd = fs.openSync(path.join(folder, name), "wx+");
            Buffer.from(memory.buffer).write(name, pointer);
            descriptors.set(fd, { offset: 0, failed: false });
            return fd;
        }),
        fopen: (name, mode) => operation(() => {
            const filename = file(name);
            const read = text(mode) === "rb";
            if (filename === path.join(folder, primary) && read && ++primaryReads === 2 && faults.beforeRead) {
                faults.beforeRead(filename);
            }
            const fd = fs.openSync(filename, read ? "r" : "w");
            descriptors.set(fd, { offset: 0, failed: false });
            return fd;
        }, 0),
        fdopen: (fd) => faults.openStreamFails ? 0 : fd,
        fclose: closeFile,
        close: closeFile,
        ftell: (fd) => descriptors.get(fd).offset,
        fseek: (fd, offset, from) => operation(() => {
            descriptors.get(fd).offset = offset + (from === 2 ? fs.fstatSync(fd).size : 0);
            return 0;
        }),
        fstat: (fd, pointer) => operation(() => {
            const status = fs.fstatSync(fd);
            const fields = new DataView(memory.buffer);
            fields.setBigUint64(pointer, BigInt(status.size), true);
            fields.setUint32(pointer + 8, status.isFile() ? 1 : 0, true);
            return 0;
        }),
        fread: (pointer, size, count, fd) => {
            const fileHandle = descriptors.get(fd);
            const target = Buffer.from(memory.buffer, pointer, size * count);
            const bytesRead = operation(() => fs.readSync(fd, target, 0, target.length, fileHandle.offset));
            if (bytesRead < 0) {
                fileHandle.failed = true;
                return 0;
            }
            fileHandle.offset += bytesRead;
            return Math.floor(bytesRead / size);
        },
        fwrite: (pointer, size, count, fd) => operation(() => {
            if (faults.writeFails) return 0;
            const fileHandle = descriptors.get(fd);
            const source = Buffer.from(memory.buffer, pointer, size * count);
            const written = fs.writeSync(fd, source, 0, source.length, fileHandle.offset);
            fileHandle.offset += written;
            return Math.floor(written / size);
        }, 0),
        ferror: (fd) => +descriptors.get(fd).failed,
        fsync: (fd) => operation(() => {
            if (faults.syncFails) return -1;
            fs.fsyncSync(fd);
            return 0;
        }),
        rename: (oldName, newName) => operation(() => {
            if (faults.renameFails) return -1;
            fs.renameSync(file(oldName), file(newName));
            return 0;
        }),
        remove: (name) => operation(() => { fs.unlinkSync(file(name)); return 0; }),
        fchmod: (fd, mode) => operation(() => { fs.fchmodSync(fd, mode); return 0; }),
    };
    try {
        for (const [name, bytes] of Object.entries(initial)) fs.writeFileSync(path.join(folder, name), bytes);
        const instance = await WebAssembly.instantiate(module, { env });
        memory = instance.exports.memory;
        await test(instance.exports, get);
        assert.equal(descriptors.size, 0, "all opened configuration descriptors were closed");
        assert(!fs.readdirSync(folder).some((name) => name.startsWith(primary + ".tmp.")), "no unsuccessful write remains");
    } finally {
        for (const fd of descriptors.keys()) fs.closeSync(fd);
        for (const name of fs.readdirSync(folder)) {
            assert(names.has(name) || temporaryName.test(name));
            fs.rmSync(path.join(folder, name), { force: true });
        }
        fs.rmdirSync(folder);
    }
}

for (const [index, wasm] of process.argv.slice(2).entries()) {
    const testBackend = index === 1;
    const module = await WebAssembly.compile(fs.readFileSync(wasm));
    const good = stored(testBackend, 10, { auth: true });
    const older = stored(testBackend, 12, { version: 0, auth: true });
    const other = stored(!testBackend, 11, { auth: true });
    const updated = stored(testBackend, 42);
    const malformed = Buffer.from([1]);
    const newer = stored(testBackend, 99, { version: 6 });
    const written = testBackend ? 64 : 0;
    const success = written | 2 | 4 | 8 | 16;
    const blocked = written | 1 | 32;

    await withConfig(module, { [primary]: good }, {}, (native, read) => {
        assert.equal(native.startAccount(), success, "matching credentials restored");
        assert.deepEqual(read(primary), good, "startup leaves the current configuration unchanged");
        native.saveAccount(42);
        assert.deepEqual(read(primary), updated, "normal production write succeeds");
        assert.equal(read(backup), null);
    });
    await withConfig(module, { [primary]: malformed, [backup]: older }, {}, (native, read) => {
        assert.equal(native.startAccount(), success, "valid backup restores matching credentials");
        assert.deepEqual(read(primary), older);
        assert.equal(read(backup), null);
    });
    const recoveryFault = { renameFails: true };
    await withConfig(module, { [primary]: malformed, [backup]: good }, recoveryFault, (native, read) => {
        assert.equal(native.startAccount(), success, "matching backup read in place after rename failure");
        native.saveAccount(42);
        assert.deepEqual(read(primary), malformed);
        assert.deepEqual(read(backup), good);
        recoveryFault.renameFails = false;
        native.saveAccount(42);
        assert.deepEqual(read(primary), updated, "writing resumes after the backup can be restored");
        assert.equal(read(backup), null);
    });
    await withConfig(module, { [primary]: good, [backup]: malformed }, {}, (native, read) => {
        assert.equal(native.startAccount(), success);
        native.saveAccount(42);
        assert.deepEqual(read(primary), updated, "malformed backup does not prevent routine writes");
        assert.equal(read(backup), null);
    });
    await withConfig(module, { [primary]: good, [backup]: other }, {}, (native, read) => {
        assert.equal(native.startAccount(), success, "stale opposite backup cannot replace matching primary");
        assert.deepEqual(read(backup), other, "read leaves the opposite backup intact");
        native.saveAccount(42);
        assert.deepEqual(read(primary), updated);
        assert.deepEqual(read(isolated + ".000001"), other, "the opposite backup remains byte-identical");
        assert.equal(read(backup), null);
    });
    await withConfig(module, { [primary]: good, [backup]: other, [isolated]: good }, {}, (native, read) => {
        assert.equal(native.startAccount(), success);
        native.saveAccount(42);
        assert.deepEqual(read(primary), updated, "an earlier isolated backup cannot prevent saving");
        assert.equal(read(backup), null);
        assert.deepEqual(read(isolated), good, "previously isolated bytes are unchanged");
        assert.deepEqual(read(isolated + ".000001"), other, "new isolation is preserved separately");
    });
    await withConfig(module, { [primary]: good, [backup]: other }, { renameFails: true }, (native, read) => {
        assert.equal(native.startAccount(), success);
        native.saveAccount(42);
        assert.deepEqual(read(primary), good, "isolation failure preserves the active file");
        assert.deepEqual(read(backup), other, "isolation failure preserves the other backend's file");
        assert.equal(read(isolated + ".000001"), null);
    });
    for (const fault of ["openStreamFails", "writeFails", "syncFails", "renameFails"]) {
        const faults = { [fault]: true };
        await withConfig(module, { [primary]: good }, faults, (native, read) => {
            assert.equal(native.startAccount(), success);
            native.saveAccount(42);
            assert.deepEqual(read(primary), good, fault + " preserves the complete primary on failure");
            assert.equal(read(backup), null, "no obsolete backup can roll the configuration back");
            faults[fault] = false;
            native.saveAccount(42);
            assert.deepEqual(read(primary), updated, fault + " permits a clean retry");
            assert.equal(read(backup), null);
        });
    }
    for (const existing of [
        { [primary]: other }, { [backup]: other }, { [primary]: other, [backup]: good },
        { [primary]: good, [backup]: newer },
    ]) {
        await withConfig(module, existing, {}, (native, read) => {
            assert.equal(native.startAccount(), blocked, "no engine, datacenter or authorization initialization");
            native.saveAccount(42);
            for (const name of names) assert.deepEqual(read(name), existing[name] ?? null, "no changes when rejected");
        });
    }
    await withConfig(module, { [primary]: good }, { beforeRead: (file) => fs.writeFileSync(file, other) }, (native, read) => {
        assert.equal(native.startAccount(), blocked, "backend rechecked after opening the accepted header");
        native.saveAccount(42);
        assert.deepEqual(read(primary), other);
    });
    await withConfig(module, { [primary]: good }, { beforeRead: fs.unlinkSync }, (native, read) => {
        assert.equal(native.startAccount(), blocked, "vanished verified file cannot create a fresh identity");
        native.saveAccount(42);
        assert.equal(read(primary), null);
    });
    console.log(`PASS 17 native Config.cpp/startup and retry cases (${testBackend ? "Test DC" : "production"} binary)`);
}
