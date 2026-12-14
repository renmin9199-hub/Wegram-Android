package org.telegram.messenger;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.UriMatcher;
import android.database.Cursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.os.SystemClock;
import android.text.TextUtils;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;

import java.io.File;
import java.io.FileNotFoundException;
import java.util.HashMap;
import java.util.List;

public class NotificationImageProvider extends ContentProvider implements NotificationCenter.NotificationCenterDelegate {

	private static String authority;
	private static UriMatcher matcher;

	private static final class FileWait {
		final long startedAt = SystemClock.elapsedRealtime();
		int readers;
	}

	private final Object sync = new Object();
	private final HashMap<String, FileWait> waitingForFiles = new HashMap<>();

	public static String getAuthority() {
		if (authority == null) {
			authority = ApplicationLoader.getApplicationId() + ".notification_image_provider";
		}
		return authority;
	}

	private static UriMatcher getUriMatcher() {
		if (matcher == null) {
			matcher = new UriMatcher(UriMatcher.NO_MATCH);
			matcher.addURI(getAuthority(), "msg_media_raw/#/*", 1); // content://org.telegram..../msg_media_raw/account/filename.ext
		}
		return matcher;
	}

	@Override
	public boolean onCreate() {
		for (int i = 0; i < UserConfig.MAX_ACCOUNT_COUNT; i++) {
			NotificationCenter.getInstance(i).addObserver(this, NotificationCenter.fileLoaded);
		}
		return true;
	}

	@Override
	public void shutdown() {
		for (int i = 0; i < UserConfig.MAX_ACCOUNT_COUNT; i++) {
			NotificationCenter.getInstance(i).removeObserver(this, NotificationCenter.fileLoaded);
		}
	}

	@Nullable
	@Override
	public Cursor query(@NonNull Uri uri, @Nullable String[] projection, @Nullable String selection, @Nullable String[] selectionArgs, @Nullable String sortOrder) {
		return null;
	}

	@Nullable
	@Override
	public String getType(@NonNull Uri uri) {
		return null;
	}

	@Nullable
	@Override
	public Uri insert(@NonNull Uri uri, @Nullable ContentValues values) {
		return null;
	}

	@Override
	public int delete(@NonNull Uri uri, @Nullable String selection, @Nullable String[] selectionArgs) {
		return 0;
	}

	@Override
	public int update(@NonNull Uri uri, @Nullable ContentValues values, @Nullable String selection, @Nullable String[] selectionArgs) {
		return 0;
	}

	@Nullable
	@Override
	public String[] getStreamTypes(@NonNull Uri uri, @NonNull String mimeTypeFilter) {
		if (mimeTypeFilter.startsWith("*/") || mimeTypeFilter.startsWith("image/")) {
			return new String[]{"image/jpeg", "image/png", "image/webp"};
		}
		return null;
	}

	@Nullable
	@Override
	public ParcelFileDescriptor openFile(@NonNull Uri uri, @NonNull String mode) throws FileNotFoundException {
		if (!"r".equals(mode)) {
			throw new SecurityException("Can only open files for read");
		}
		if (getUriMatcher().match(uri) == 1) {
			List<String> path = uri.getPathSegments();
			int account;
			try {
				account = Integer.parseInt(path.get(1));
			} catch (NumberFormatException e) {
				throw new FileNotFoundException("Invalid notification account");
			}
			String name = path.get(2);
			String finalPath = uri.getQueryParameter("final_path");
			String fallbackPath = uri.getQueryParameter("fallback");
			if (account < 0 || account >= UserConfig.MAX_ACCOUNT_COUNT || TextUtils.isEmpty(finalPath)) {
				throw new FileNotFoundException("Invalid notification image URI");
			}
			File finalFile = new File(finalPath);
			ApplicationLoader.postInitApplication();
			if (AndroidUtilities.isInternalUri(Uri.fromFile(finalFile))) {
				throw new SecurityException("trying to read internal file");
			}
			if (!finalFile.exists()) {
				final String key = account + ":" + name;
				synchronized (sync) {
					final FileWait wait = waitingForFiles.computeIfAbsent(key, ignored -> new FileWait());
					wait.readers++;
					try {
						while (!finalFile.exists()) {
							final long remaining = 3000 - (SystemClock.elapsedRealtime() - wait.startedAt);
							if (remaining <= 0) {
								break;
							}
							sync.wait(remaining);
						}
					} catch (InterruptedException e) {
						Thread.currentThread().interrupt();
					} finally {
						if (--wait.readers == 0) {
							waitingForFiles.remove(key);
						}
					}
				}
				if (!finalFile.exists()) {
					if (TextUtils.isEmpty(fallbackPath)) {
						throw new FileNotFoundException("Download timed out");
					}
					File file = new File(fallbackPath);
					if (AndroidUtilities.isInternalUri(Uri.fromFile(file))) {
						throw new SecurityException("trying to read internal file");
					}
					return ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY);
				}
				if (AndroidUtilities.isInternalUri(Uri.fromFile(finalFile))) {
					throw new SecurityException("trying to read internal file");
				}
			}
			return ParcelFileDescriptor.open(finalFile, ParcelFileDescriptor.MODE_READ_ONLY);
		}
		throw new FileNotFoundException("Invalid URI");
	}

	@Override
	public void didReceivedNotification(int id, int account, Object... args) {
		if (id == NotificationCenter.fileLoaded) {
			synchronized (sync) {
				if (waitingForFiles.containsKey(account + ":" + args[0])) {
					sync.notifyAll();
				}
			}
		}
	}
}
