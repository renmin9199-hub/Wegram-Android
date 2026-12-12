/*
 * This is the source code of tgnet library v. 1.1
 * It is licensed under GNU GPL v. 2 or later.
 * You should have received a copy of the license in this archive (see LICENSE).
 *
 * Copyright Nikolai Kudashov, 2015-2018.
 */

#include <sys/stat.h>
#include <unistd.h>
#include <errno.h>
#include <cstring>
#include "Config.h"
#include "ConnectionsManager.h"
#include "FileLog.h"
#include "BuffersStorage.h"

namespace {
enum class AccountHeader { Absent, Malformed, Unverified, Production, Test };

AccountHeader readAccountHeader(const std::string &path) {
    FILE *file = fopen(path.c_str(), "rb");
    if (file == nullptr) {
        return errno == ENOENT ? AccountHeader::Absent : AccountHeader::Unverified;
    }
    struct stat status{};
    uint32_t header[3];
    bool statOk = fstat(fileno(file), &status) == 0 && S_ISREG(status.st_mode);
    size_t count = statOk ? fread(header, sizeof(uint32_t), 3, file) : 0;
    bool readError = ferror(file);
    fclose(file);
    if (!statOk || readError) {
        return AccountHeader::Unverified;
    }
    if (count != 3 || header[0] < 8 || static_cast<uint64_t>(header[0]) + sizeof(uint32_t) > static_cast<uint64_t>(status.st_size)) {
        return AccountHeader::Malformed;
    }
    // Keep this header in sync with ConnectionsManager::loadConfig and the Java metadata reader.
    if (header[1] > 5) {
        return AccountHeader::Unverified;
    }
    if (header[2] == 0x997275b5) {
        return AccountHeader::Test;
    }
    return header[2] == 0xbc799737 ? AccountHeader::Production : AccountHeader::Malformed;
}
}

Config::Config(int32_t instance, std::string fileName) {
    instanceNum = instance;
    configPath = ConnectionsManager::getInstance(instanceNum).currentConfigPath + fileName;
    backupPath = configPath + ".bak";
    if (fileName == "tgnet.dat") {
        const AccountHeader expected = ConnectionsManager::isTestBackend() ? AccountHeader::Test : AccountHeader::Production;
        const AccountHeader opposite = expected == AccountHeader::Test ? AccountHeader::Production : AccountHeader::Test;
        AccountHeader backup = readAccountHeader(backupPath);
        AccountHeader primary = readAccountHeader(configPath);
        if (primary == opposite) {
            // The login slot can still describe an account on the primary file's backend.
            rejectAccountBackend();
        } else if (backup == expected) {
            verifiedAccountConfig = true;
            // POSIX rename replaces atomically and leaves both files intact on failure.
            readAccountBackupInPlace = rename(backupPath.c_str(), configPath.c_str()) != 0;
        } else {
            verifiedAccountConfig = primary == expected;
            discardMalformedAccountBackupOnWrite = backup == AccountHeader::Malformed && verifiedAccountConfig;
            preserveOppositeAccountBackup = backup == opposite && verifiedAccountConfig;
            unverifiedAccountBackend = backup == AccountHeader::Unverified
                    || (!verifiedAccountConfig && (primary != AccountHeader::Absent || backup != AccountHeader::Absent));
        }
        return;
    }
    FILE *backup = fopen(backupPath.c_str(), "rb");
    if (backup != nullptr) {
        if (LOGS_ENABLED) DEBUG_D("Config(%p, %s) backup file found %s", this, configPath.c_str(), backupPath.c_str());
        fclose(backup);
        remove(configPath.c_str());
        rename(backupPath.c_str(), configPath.c_str());
    }
}

NativeByteBuffer *Config::readConfig() {
    if (unverifiedAccountBackend) {
        return nullptr;
    }
    NativeByteBuffer *buffer = nullptr;
    const auto &path = readAccountBackupInPlace ? backupPath : configPath;
    FILE *file = fopen(path.c_str(), "rb");
    if (file != nullptr) {
        fseek(file, 0, SEEK_END);
        long fileSize = ftell(file);
        if (fseek(file, 0, SEEK_SET)) {
            if (LOGS_ENABLED) DEBUG_E("Config(%p, %s) failed fseek to begin, reopen it", this, configPath.c_str());
            fclose(file);
            file = fopen(path.c_str(), "rb");
            if (file == nullptr) {
                if (verifiedAccountConfig) {
                    rejectAccountBackend();
                }
                return nullptr;
            }
        }
        uint32_t size = 0;
        size_t bytesRead = fread(&size, sizeof(uint32_t), 1, file);
        if (LOGS_ENABLED) DEBUG_D("Config(%p, %s) load, size = %u, fileSize = %u", this, configPath.c_str(), size, (uint32_t) fileSize);
        if (bytesRead > 0 && size > 0 && (int32_t) size < fileSize) {
            buffer = BuffersStorage::getInstance().getFreeBuffer(size);
            if (fread(buffer->bytes(), sizeof(uint8_t), size, file) != size) {
                buffer->reuse();
                buffer = nullptr;
            }
        }
        fclose(file);
    }
    if (buffer == nullptr && verifiedAccountConfig) {
        rejectAccountBackend();
    }
    return buffer;
}

void Config::writeConfig(NativeByteBuffer *buffer) {
    if (unverifiedAccountBackend || readAccountBackupInPlace) {
        return;
    }
    if (preserveOppositeAccountBackup) {
        // Preserve the other backend's data before freeing the regular transaction backup path.
        const std::string isolatedBackup = backupPath + ".other-backend";
        if (link(backupPath.c_str(), isolatedBackup.c_str()) != 0 || remove(backupPath.c_str()) != 0) {
            return;
        }
        preserveOppositeAccountBackup = false;
    }
    if (discardMalformedAccountBackupOnWrite) {
        // Keep the verified primary untouched until it can become the transaction backup.
        if (remove(backupPath.c_str()) != 0 && errno != ENOENT) {
            return;
        }
        discardMalformedAccountBackupOnWrite = false;
    }
    if (LOGS_ENABLED) DEBUG_D("Config(%p, %s) start write config", this, configPath.c_str());
    FILE *file = fopen(configPath.c_str(), "rb");
    FILE *backup = fopen(backupPath.c_str(), "rb");
    bool error = false;
    bool hasBackupFile = false;
    if (file != nullptr) {
        if (backup == nullptr) {
            fclose(file);
            if (rename(configPath.c_str(), backupPath.c_str()) != 0) {
                if (LOGS_ENABLED) DEBUG_E("Config(%p) unable to rename file %s to backup file %s", this, configPath.c_str(), backupPath.c_str());
                error = true;
            } else {
                hasBackupFile = true;
            }
        } else {
            fclose(file);
            fclose(backup);
            remove(configPath.c_str());
        }
    }
    if (error) {
        return;
    }
    file = fopen(configPath.c_str(), "wb");
    if (chmod(configPath.c_str(), 0660)) {
        if (LOGS_ENABLED) DEBUG_E("Config(%p, %s) chmod failed", this, configPath.c_str());
    }
    if (file == nullptr) {
        if (LOGS_ENABLED) DEBUG_E("Config(%p, %s) unable to open file for writing", this, configPath.c_str());
        return;
    }
    uint32_t size = buffer->position();
    if (fwrite(&size, sizeof(uint32_t), 1, file) == 1) {
        if (fwrite(buffer->bytes(), sizeof(uint8_t), size, file) != size) {
            if (LOGS_ENABLED) DEBUG_E("Config(%p, %s) failed to write config data to file", this, configPath.c_str());
            error = true;
        }
    } else {
        if (LOGS_ENABLED) DEBUG_E("Config(%p, %s) failed to write config size to file", this, configPath.c_str());
        error = true;
    }
    if (fflush(file)) {
        if (LOGS_ENABLED) DEBUG_E("Config(%p, %s) fflush failed", this, configPath.c_str());
        error = true;
    }
    int fd = fileno(file);
    if (fd == -1) {
        if (LOGS_ENABLED) DEBUG_E("Config(%p, %s) fileno failed", this, configPath.c_str());
        error = true;
    } else {
        if (LOGS_ENABLED) DEBUG_D("Config(%p, %s) fileno = %d", this, configPath.c_str(), fd);
    }
    if (fd != -1 && fsync(fd) == -1) {
        if (LOGS_ENABLED) DEBUG_E("Config(%p, %s) fsync failed", this, configPath.c_str());
        error = true;
    }
    if (fclose(file)) {
        if (LOGS_ENABLED) DEBUG_E("Config(%p, %s) fclose failed", this, configPath.c_str());
        error = true;
    }
    if (error) {
        if (LOGS_ENABLED) DEBUG_E("Config(%p, %s) failed to write config", this, configPath.c_str());
        if (remove(configPath.c_str())) {
            if (LOGS_ENABLED) DEBUG_E("Config(%p, %s) remove config failed", this, configPath.c_str());
        }
    } else {
        if (hasBackupFile && remove(backupPath.c_str())) {
            if (LOGS_ENABLED) DEBUG_E("Config(%p, %s) remove backup failed, %s", this, backupPath.c_str(), strerror(errno));
        }
    }
    if (!error) {
        if (LOGS_ENABLED) DEBUG_D("Config(%p, %s) config write ok", this, configPath.c_str());
    }
}
