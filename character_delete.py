"""Safe deletion of one character from Neo Studio's character selection.

Only files that are unambiguously owned by the named character are removed:
prepared-character folders, generated character-view folders, and a small
allow-list of character asset filenames.  Anything still referenced by a
project or series manifest is kept and reported as shared, so deleting a
character from the selection never breaks an existing project.
"""
import json
import re
import shutil
from pathlib import Path

PREPARED_RE = re.compile(r"^(.+)_([0-9]{13})_([a-f0-9]{8})$")
VIEW_ID_RE = re.compile(r"^[a-f0-9]{64}$")
MAX_REF_BYTES = 10_000_000


def validate_name(name):
    if not isinstance(name, str):
        raise ValueError("Character name is required")
    name = name.strip()
    if not name or len(name) > 100:
        raise ValueError("Invalid character name")
    if name in (".", "..") or any(c in name for c in "/\\\x00") or any(ord(c) < 32 for c in name):
        raise ValueError("Invalid character name")
    return name


def _reference_text(work):
    """Text of project/series manifests, used only to protect shared files."""
    chunks = []
    roots = [work / "Projects", work / "Series"]
    for root in roots:
        if root.is_symlink() or not root.is_dir():
            continue
        for path in root.rglob("*.json"):
            try:
                if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_REF_BYTES:
                    continue
                chunks.append(path.read_text(errors="ignore"))
            except OSError:
                continue
    return "\n".join(chunks)


def _referenced(refs, *needles):
    return any(needle and needle in refs for needle in needles)


def _inside(root, path):
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (OSError, ValueError):
        return False


def _delete_tree(work, path, deleted):
    if path.is_symlink() or not path.is_dir() or not _inside(work, path):
        return False
    shutil.rmtree(path)
    deleted.append(str(path.relative_to(work)))
    return True


def _delete_file(work, path, deleted):
    if path.is_symlink() or not path.is_file() or not _inside(work, path):
        return False
    path.unlink()
    deleted.append(str(path.relative_to(work)))
    return True


def _asset_candidates(name):
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    compact = re.sub(r"[^A-Za-z0-9]+", "", name)
    names = []
    if slug:
        names += [f"cast_{slug}.png", f"{slug}.png"]
    if compact:
        names += [f"Universal_{compact}.png", f"Cast_{compact}.png"]
    if re.fullmatch(r"[A-Za-z0-9 _-]+", name):
        names += [f"{name}.png", f"Cast_{name}.png"]
    return list(dict.fromkeys(names))


def delete_character(work, name, path=None, character_views=None):
    work = Path(work)
    name = validate_name(name)
    if path is not None and not isinstance(path, str):
        raise ValueError("Invalid character path")

    # A prepared-character URL narrows deletion to that exact folder and
    # must agree with the name; anything else is rejected, never guessed.
    only_folder = None
    if path:
        match = re.fullmatch(r"/Characters/([A-Za-z0-9_-]+)/Cutout\.png", path)
        if not match:
            raise ValueError("Invalid character path")
        only_folder = match.group(1)
        prepared = PREPARED_RE.fullmatch(only_folder)
        if not prepared or prepared.group(1) != name:
            raise ValueError("Character path does not match name")

    refs = _reference_text(work)
    deleted, kept_shared = [], []

    # Prepared character folders (+ their hard-linked Cast_ asset).
    cast_root = work / "Characters"
    if cast_root.is_dir() and not cast_root.is_symlink():
        for folder in sorted(cast_root.iterdir()):
            match = PREPARED_RE.fullmatch(folder.name)
            if not match or match.group(1) != name:
                continue
            if only_folder and folder.name != only_folder:
                continue
            asset = work / "Assets" / f"Cast_{folder.name}.png"
            if _referenced(refs, f"Characters/{folder.name}", f"/Characters/{folder.name}"):
                kept_shared.append(str(folder.relative_to(work)))
            else:
                _delete_tree(work, folder, deleted)
            if asset.exists() or asset.is_symlink():
                if _referenced(refs, f"Assets/{asset.name}", f"/Assets/{asset.name}"):
                    kept_shared.append(str(asset.relative_to(work)))
                else:
                    _delete_file(work, asset, deleted)

    # Generated 5-view folders whose manifest names this character.
    views_root = work / "CharacterViews"
    view_ids = []
    if views_root.is_dir() and not views_root.is_symlink():
        for folder in sorted(views_root.iterdir()):
            if not VIEW_ID_RE.fullmatch(folder.name) or folder.is_symlink() or not folder.is_dir():
                continue
            try:
                record = json.loads((folder / "views.json").read_text())
            except (OSError, ValueError):
                continue
            if record.get("name") != name:
                continue
            if _referenced(refs, f"CharacterViews/{folder.name}", f"/character-views/{folder.name}"):
                kept_shared.append(str(folder.relative_to(work)))
            else:
                view_ids.append(folder.name)
    if view_ids and character_views is not None:
        # Stop/tombstone any in-flight view worker before removing folders.
        character_views.forget(view_ids)
    for view_id in view_ids:
        _delete_tree(work, views_root / view_id, deleted)

    # Allow-listed character asset filenames, unless a project/series
    # manifest still references them (shared assets are always kept).
    assets_root = work / "Assets"
    if assets_root.is_dir() and not assets_root.is_symlink():
        for filename in _asset_candidates(name):
            asset = assets_root / filename
            if not (asset.exists() or asset.is_symlink()):
                continue
            if _referenced(refs, f"Assets/{filename}", f"/Assets/{filename}"):
                kept_shared.append(str(asset.relative_to(work)))
            else:
                _delete_file(work, asset, deleted)

    return {
        "name": name,
        "deleted": deleted,
        "kept_shared": sorted(set(kept_shared)),
        "deleted_count": len(deleted),
    }
