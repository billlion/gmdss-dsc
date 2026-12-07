"""Choose an installed rigctld on the DSC server, without uploading files.

SPDX-License-Identifier: GPL-3.0-or-later
"""
import asyncio
import os
from pathlib import Path
import shutil
import string


def _locations(executable):
    value = str(executable or "").strip().strip('"')
    home = Path.home()
    places = {str(home): "Home folder"}
    if os.name == "nt":
        for letter in string.ascii_uppercase:
            drive = Path(f"{letter}:\\")
            if drive.is_dir():
                places[str(drive)] = str(drive)
        for variable in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            if os.environ.get(variable):
                path = Path(os.environ[variable])
                if path.is_dir():
                    places[str(path)] = variable
    else:
        places["/"] = "Filesystem root"
    found = shutil.which(value) if value else None
    candidate = Path(found or value).expanduser() if value else home
    if found or candidate.is_absolute() or candidate.parent != Path("."):
        # A mistyped filename can still lead us to its existing parent folder.
        for path in (candidate, *candidate.parents):
            try:
                if path.is_dir():
                    return path.absolute(), places
            except OSError:
                continue
    return Path(os.environ.get("ProgramFiles", str(home))), places


def _entries(directory):
    rows = []
    for path in directory.iterdir():
        if path.name.startswith("."):
            continue
        try:
            folder = path.is_dir()
            if folder or (path.name.lower() in ("rigctld", "rigctld.exe") and path.is_file()):
                rows.append({"path": str(path), "name": path.name,
                             "kind": "Folder" if folder else "Executable"})
        except OSError:
            continue
    return sorted(rows, key=lambda row: (row["kind"] != "Folder", row["name"].casefold()))


async def choose_rigctld(executable):
    """Return a server path or None. Selection never launches an executable."""
    from nicegui import ui

    directory, places = await asyncio.to_thread(_locations, executable)
    rows = []
    loading = False

    def selection():
        selected = table.selected
        if not selected:
            return None
        # Only use entries from our own directory listing, not client metadata.
        return next((row for row in rows if row["path"] == selected[0].get("path")), None)

    def update_buttons():
        row = selection()
        open_folder.set_enabled(not loading and row is not None and row["kind"] == "Folder")
        use_file.set_enabled(not loading and row is not None and row["kind"] == "Executable")
        up.set_enabled(not loading and directory != directory.parent)
        locations.set_enabled(not loading)

    async def navigate(target):
        nonlocal directory, rows, loading
        if loading or dialog.is_deleted:
            return
        loading = True
        update_buttons()
        table.props("loading")
        try:
            new_rows = await asyncio.to_thread(_entries, target)
            if dialog.is_deleted:
                return
            directory, rows = target, new_rows
            folder_label.set_text(str(directory))
            table.selected.clear()
            table.rows = rows
            table.pagination = {"rowsPerPage": 10, "page": 1}
            table.update()
            problem.set_text("" if rows else "No folders or rigctld executables here.")
        except OSError as exc:
            if not dialog.is_deleted:
                problem.set_text(f"Cannot read folder: {exc}")
        finally:
            loading = False
            if not dialog.is_deleted:
                table.props(remove="loading")
                update_buttons()

    async def open_selected():
        row = selection()
        if row and row["kind"] == "Folder":
            await navigate(Path(row["path"]))

    async def use_selected():
        row = selection()
        if not row or row["kind"] != "Executable" or loading:
            return
        # The file may have disappeared since the directory was displayed.
        if await asyncio.to_thread(Path(row["path"]).is_file):
            if not dialog.is_deleted:
                dialog.submit(row["path"])
        elif not dialog.is_deleted:
            problem.set_text("That file is no longer available. Choose another file.")

    with ui.dialog() as dialog, ui.card().classes("w-full max-w-2xl"):
        ui.label("Choose rigctld").classes("text-lg font-semibold")
        ui.label("Browse the computer running DSC, even when using a phone or another computer.").classes("text-sm")
        folder_label = ui.label(str(directory)).classes("break-all w-full")
        with ui.row().classes("w-full items-center"):
            up = ui.button("Up one folder", icon="arrow_upward",
                           on_click=lambda: navigate(directory.parent)).props("flat no-caps")
            locations = ui.select(places, label="Jump to folder",
                on_change=lambda e: navigate(Path(e.value)) if e.value else None).classes("flex-grow")
        table = ui.table(columns=[
            {"name": "name", "label": "Name", "field": "name", "align": "left", "classes": "whitespace-normal break-all"},
            {"name": "kind", "label": "Type", "field": "kind", "align": "left"},
        ], rows=[], row_key="path", selection="single", pagination=10,
            on_select=lambda _: update_buttons()).classes("w-full")
        problem = ui.label().classes("text-red-800 break-all")
        ui.label("Showing folders and rigctld / rigctld.exe. Select a row, then open the folder or use the executable.").classes("text-sm")
        with ui.row().classes("w-full justify-end"):
            ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
            open_folder = ui.button("Open folder", on_click=open_selected).props("outline no-caps")
            use_file = ui.button("Use executable", on_click=use_selected).props("no-caps")
    try:
        await navigate(directory)
        return await dialog
    finally:
        if not dialog.is_deleted:
            dialog.delete()
