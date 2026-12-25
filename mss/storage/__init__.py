"""Storage backends for Mare Save Sync (top folder MareSaveSync/ in My Drive, the synced folder or on the server).

All expose the same methods:
    describe() list_games() added_times() create_game(name) delete_game(name, purge=False)
    get_game_config(name) set_game_config(name, cfg)
    list_files(name) -> {rel: FileInfo}
    upload(name, rel, src_path, mtime) download(name, rel, dest_path)
    delete(name, rel) read_bytes(name, rel)
    history_files(name) -> {file name: size}   upload_history(name, fname, src)
    download_history(name, fname, dest) delete_history(name, fname)
    read_all_stats() write_stats(device_id, doc) read_play_history(since, skip_device)
    read_art(name) write_art(name, art)
    art_files(name) upload_art_file(name, fname, src) download_art_file(name, fname, dest)
    delete_art_file(name, fname)
    read_info(name) write_info(name, info)

Everything about a game lives in its own folder: the saves, savesync.json, an art/ folder (art.json + images)
a playtime/ folder (one file per PC) and a history/ folder (snapshots kept on every PC). Removing a game just hides the folder, so everything comes back if
the game is added again; removing with purge deletes the folder.
"""
from .common import Locked, is_offline_error
from .folder import FolderBackend
from .gdrive import DriveBackend, find_client_config
from .webdav import DavBackend

NAMES = {"gdrive": "Google Drive", "folder": "Synced folder", "webdav": "WebDAV"}     # by a backend's `kind`

__all__ = ["NAMES", "DavBackend", "DriveBackend", "FolderBackend", "Locked", "find_client_config",
           "is_offline_error"]
