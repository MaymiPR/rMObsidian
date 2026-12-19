import {
	App,
	MarkdownView,
	Menu,
	Notice,
	Plugin,
	PluginSettingTab,
	Setting,
	SettingGroup,
	TAbstractFile,
	TFile,
	TFolder,
	addIcon,
	debounce,
	normalizePath,
	requireApiVersion,
	setIcon,
} from "obsidian";
import {
	Choices,
	Conflict,
	ConflictMode,
	CopyDeleted,
	Request,
	TrashItem,
	SETTINGS_PATH,
	SILENT_AFTER_MS,
	STATUS_PATH,
	ServerStatus,
	SyncSettings,
	TextSize,
	ago,
	defaultSettings,
	diffLines,
	isOn,
	parentOf,
	parseSettings,
	parseStatus,
} from "./model";
import { FolderModal, summary } from "./folders";
import { findSpelling, spellings, writeTo } from "./spelling";
import { AgreeModal, Line, ListModal } from "./lists";
import { Choice, CompareModal } from "./compare";
import { remarkableNumbering } from "./numbers";
import { numbersFor, renumber } from "./reading";

const ICON = "rmobsidian";
// The rmObsidian mark on Obsidian's 100 x 100 icon grid: a reMarkable with a flake of volcanic glass.
const ICON_SVG =
	'<g transform="scale(1.0417)" fill="none">' +
	'<rect x="19" y="7" width="58" height="82" rx="11" stroke="currentColor" stroke-width="5"/>' +
	'<path d="M49.5 23.5 L63 44.5 L56.5 70 L41 72.5 L33 48.5 Z" fill="currentColor" stroke="currentColor" stroke-width="4" stroke-linejoin="round"/>' +
	'<path d="M47.5 51 L49.9 18.5 M47.5 51 L58.6 74.5 M47.5 51 L28.1 47.7" stroke="var(--background-primary)" stroke-width="2.6"/>' +
	"</g>";

type FolderKind = "send" | "import";
type PageId = "notes" | "removing";
const PAGES: Record<PageId, string> = {
	notes: "Notes and notebooks",
	removing: "Removing and deleting",
};

export default class RmObsidianPlugin extends Plugin {
	settings: SyncSettings = defaultSettings();
	status: ServerStatus | null = null;
	/** True once the settings came from the file or from what the server reported. */
	ready = false;
	private tab: RmObsidianSettingTab | null = null;
	private barEl: HTMLElement | null = null;
	private seenConflicts: Set<string> | null = null;

	async onload() {
		addIcon(ICON, ICON_SVG);
		this.tab = new RmObsidianSettingTab(this.app, this);
		this.addSettingTab(this.tab);

		// List numbers as the reMarkable counts them, for notes that sync. Display only.
		this.registerEditorExtension(remarkableNumbering((path) => this.settings.display.remarkableNumbers && this.syncs(path)));
		// The same in the reading view, where each drawn block is renumbered.
		this.registerMarkdownPostProcessor((el, ctx) => {
			if (!this.settings.display.remarkableNumbers || !this.syncs(ctx.sourcePath)) return;
			if (!el.querySelector("ol")) return;
			const section = ctx.getSectionInfo(el);
			if (section) renumber(el, numbersFor(section.text, section.lineStart, section.lineEnd));
		});
		this.barEl = this.addStatusBarItem();
		this.barEl.addClass("mod-clickable");
		this.barEl.addEventListener("click", () => {
			const first = this.openConflicts()[0];
			if (first) void this.compare(first);
		});
		this.addCommand({
			id: "compare-conflict",
			name: "Compare a note changed in both places",
			checkCallback: (checking) => {
				const first = this.openConflicts()[0];
				if (!first) return false;
				if (!checking) void this.compare(first);
				return true;
			},
		});

		this.addCommand({
			id: "edit-as-notebook",
			name: "Edit this note on the reMarkable as a notebook",
			checkCallback: (checking) => this.switchCommand(checking, "notebook"),
		});
		this.addCommand({
			id: "back-to-document",
			name: "Turn this note back into a document on the reMarkable",
			checkCallback: (checking) => this.switchCommand(checking, "pdf"),
		});
		this.addCommand({
			id: "archive-on-server",
			name: "Archive this note's reMarkable copy on the server",
			checkCallback: (checking) => {
				const file = this.app.workspace.getActiveFile();
				if (!file || !this.archivable(file)) return false;
				if (!checking) void this.archiveNote(file);
				return true;
			},
		});
		this.registerEvent(
			this.app.workspace.on("file-menu", (menu: Menu, file: TAbstractFile) => {
				if (!(file instanceof TFile)) return;
				const mode = this.remarkableMode(file);
				if (mode !== null) {
					menu.addItem((item) =>
						item
							.setTitle(mode === "notebook" ? "Turn back into a document on the reMarkable" : "Edit on the reMarkable as a notebook")
							.setIcon(ICON)
							.onClick(() => void this.switchNote(file, mode === "notebook" ? "pdf" : "notebook")),
					);
				}
				if (this.archivable(file)) {
					menu.addItem((item) =>
						item
							.setTitle("Archive on the server")
							.setIcon("archive")
							.onClick(() => void this.archiveNote(file)),
					);
				}
			}),
		);

		const changed = debounce(() => void this.reload(), 400, true);
		const watch = (file: { path: string }) => {
			const path = file.path.toLowerCase();
			if (path === STATUS_PATH.toLowerCase() || path === SETTINGS_PATH.toLowerCase()) changed();
		};
		this.registerEvent(this.app.vault.on("modify", watch));
		this.registerEvent(this.app.vault.on("create", watch));
		// a note deleted by hand in the reMarkable folder can leave its folder behind, empty
		const tidy = debounce(() => void this.tidyEmptyFolders(), 2000, true);
		this.registerEvent(
			this.app.vault.on("delete", (file) => {
				if (file.path.startsWith(`${REMARKABLE_DIR}/`)) tidy();
			}),
		);
		this.app.workspace.onLayoutReady(() => void this.reload());
	}

	/** Read both files again and redraw the settings screen if it is open. */
	async reload() {
		const statusText = await this.readText(STATUS_PATH);
		this.status = statusText === null ? null : parseStatus(statusText);
		const settingsText = await this.readText(SETTINGS_PATH);
		const fromFile = settingsText === null ? null : parseSettings(settingsText);
		if (fromFile) {
			this.settings = fromFile;
			this.ready = true;
		} else if (settingsText === null && this.status && this.status.settingsFrom === "note" && !this.ready) {
			// First run: start from what the server is doing now, so nothing changes by
			// itself, and save it. From then on the server follows this file. (If the server
			// already follows a settings file, that file exists on another device and is on
			// its way here; writing a fresh one now would overwrite it.)
			this.settings = defaultSettings();
			this.settings.send = { ...this.status.choices.send };
			this.settings.import = { ...this.status.choices.import };
			this.settings.paused = this.status.paused;
			this.ready = true;
			// only as a new file: one that arrived meanwhile, under either spelling, is the settings
			// (its own create or modify event reads it again)
			if (!(await this.writeText(SETTINGS_PATH, this.serialize(this.settings), true))) {
				this.ready = false;
				return;
			}
		}
		// A request the server reports as done has no reason to stay in the settings file.
		const done = new Set(this.status?.done ?? []);
		if (this.ready && this.settings.requests.some((r) => done.has(r.id))) {
			await this.update((s) => {
				s.requests = s.requests.filter((r) => !done.has(r.id));
			});
		}
		this.announce();
		this.tab?.refresh();
		this.app.workspace.updateOptions();            // open editors pick up a changed display setting
		if (this.ready) await this.tidyEmptyFolders();
	}

	/**
	 * Removes empty folders inside the reMarkable folder, which belongs to the server. LiveSync
	 * syncs files, not folders: a folder emptied by hand (or emptied while LiveSync keeps empty
	 * folders) stays on this device, and the server can not see it to take it away. Folders
	 * elsewhere in the vault are yours and are left alone.
	 */
	async tidyEmptyFolders() {
		const top = this.app.vault.getAbstractFileByPath(REMARKABLE_DIR);
		if (!(top instanceof TFolder)) return;
		const walk = async (folder: TFolder): Promise<boolean> => {
			let empty = true;
			for (const child of [...folder.children]) {
				if (!(child instanceof TFolder) || !(await walk(child))) empty = false;
			}
			if (empty && folder !== top) await this.app.fileManager.trashFile(folder);
			return empty;
		};
		await walk(top);
	}

	/** The status bar, and a notice when a new conflict turns up. */
	private announce() {
		const conflicts = this.status?.conflicts ?? [];
		const waiting = this.status?.waiting ? 1 : 0;
		const parts: string[] = [];
		if (conflicts.length > 0) parts.push(conflicts.length === 1 ? "1 conflict" : `${conflicts.length} conflicts`);
		if (waiting > 0) parts.push("removals waiting");
		this.barEl?.setText(parts.length > 0 ? `rmObsidian: ${parts.join(", ")}` : "");
		const ids = new Set(conflicts.map((c) => c.id));
		if (this.seenConflicts !== null) {
			for (const c of conflicts) {
				if (!this.seenConflicts.has(c.id)) {
					this.announceConflict(c);
				}
			}
		}
		this.seenConflicts = ids;
	}

	/** A notice that stays until it is dealt with, with a button that opens the comparison. */
	private announceConflict(conflict: Conflict) {
		const name = conflict.note.slice(conflict.note.lastIndexOf("/") + 1).replace(/\.md$/, "");
		const body = createFragment();
		body.createDiv({ text: `${name} was changed on the reMarkable and here.` });
		body.createDiv({ cls: "rmobsidian-notice-detail", text: "Both versions are kept until you choose." });
		const button = body.createEl("button", { cls: "mod-cta rmobsidian-notice-button", text: "Compare" });
		const notice = new Notice(body, 0);
		button.addEventListener("click", (event) => {
			event.stopPropagation();
			notice.hide();
			void this.compare(conflict);
		});
	}

	/** Open the two versions of a conflict side by side. */
	async compare(conflict: Conflict, after?: () => void) {
		const both = await this.versions(conflict);
		if (!both) {
			new Notice("One of the two versions is no longer there.");
			return;
		}
		new CompareModal(this.app, conflict.note, both.remarkable, both.mine, async (choice) => {
			await this.settle(conflict, choice);
			after?.();
		}).open();
	}

	/** The conflicts still waiting: those whose kept copy is still in the vault. */
	openConflicts(): Conflict[] {
		return (this.status?.conflicts ?? []).filter((c) => this.app.vault.getAbstractFileByPath(c.copy) !== null);
	}

	/** Is this note one that travels: sent to the reMarkable, or brought in from it? */
	/** Draw open notes in reading view again, after a setting that changes how they look. */
	redrawReading() {
		this.app.workspace.iterateAllLeaves((leaf) => {
			if (leaf.view instanceof MarkdownView) leaf.view.previewMode.rerender(true);
		});
	}

	syncs(path: string): boolean {
		if (!this.ready || !path.endsWith(".md")) return false;
		return path.startsWith("reMarkable/") || isOn(this.settings.send, parentOf(path) ?? "");
	}

	/** How a note is on the reMarkable: as a document, as a notebook, or not at all (null). */
	remarkableMode(file: TFile): "pdf" | "notebook" | null {
		if (!this.ready || file.extension !== "md" || file.path.startsWith("reMarkable/")) return null;
		if (this.status?.asNotebook.includes(file.path)) return "notebook";
		return isOn(this.settings.send, parentOf(file.path) ?? "") ? "pdf" : null;
	}

	/**
	 * Can this note's reMarkable copy be archived: a sent note, or a note made from a notebook, when the server is
	 * rmfakecloud (the rmObsidian Server has no archive). The server says so in Recent activity when it has no copy.
	 */
	archivable(file: TFile): boolean {
		if (!this.ready || file.extension !== "md" || !this.status?.server.startsWith("rmfakecloud")) return false;
		if (file.path.startsWith("reMarkable/")) {
			return !file.path.startsWith("reMarkable/Trash/") && !file.path.startsWith("reMarkable/Ink/") && parentOf(file.path) !== "reMarkable";
		}
		return this.remarkableMode(file) !== null;
	}

	async archiveNote(file: TFile) {
		await this.request({ type: "archive", target: file.path });
		new Notice("Asked for. At the server's next pass the reMarkable copy goes to rmfakecloud's Archive, where Restore brings it back. The note stays here and no longer syncs.");
	}

	private switchCommand(checking: boolean, to: "notebook" | "pdf"): boolean {
		const file = this.app.workspace.getActiveFile();
		if (!file) return false;
		const mode = this.remarkableMode(file);
		if (mode === null || mode === to) return false;
		if (!checking) void this.switchNote(file, to);
		return true;
	}

	async switchNote(file: TFile, to: "notebook" | "pdf") {
		await this.request({ type: "switch", target: file.path, to });
		new Notice(
			to === "notebook"
				? "Asked for. After the reMarkable's next sync, a notebook takes the document's place."
				: "Asked for. After the reMarkable's next sync, the document is back.",
		);
	}

	/** Settle a conflict. The note holds the reMarkable's version, the copy holds this vault's. */
	async settle(conflict: Conflict, choice: Choice) {
		const note = this.app.vault.getAbstractFileByPath(conflict.note);
		const copy = this.app.vault.getAbstractFileByPath(conflict.copy);
		if (!(note instanceof TFile) || !(copy instanceof TFile)) {
			new Notice("One of the two versions is no longer there.");
			return;
		}
		if (choice !== "remarkable") {
			const remarkable = await this.app.vault.read(note);
			const mine = await this.app.vault.read(copy);
			// "Both" keeps every line of either version, in order, once.
			const text = choice === "obsidian" ? mine : diffLines(remarkable, mine).map((line) => line.text).join("\n");
			await this.app.vault.modify(note, text);
		}
		await this.app.fileManager.trashFile(copy);
		new Notice(choice === "remarkable" ? "Kept the reMarkable's version." : "Saved. It goes to the reMarkable at the next sync.");
	}

	async versions(conflict: Conflict): Promise<{ remarkable: string; mine: string } | null> {
		const note = this.app.vault.getAbstractFileByPath(conflict.note);
		const copy = this.app.vault.getAbstractFileByPath(conflict.copy);
		if (!(note instanceof TFile) || !(copy instanceof TFile)) return null;
		return { remarkable: await this.app.vault.read(note), mine: await this.app.vault.read(copy) };
	}

	/** Ask the server to do something once. */
	async request(request: Omit<Request, "id">) {
		const id = Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
		await this.update((s) => {
			s.requests.push({ id, ...request });
		});
	}

	/** Has this been asked for, and not yet reported as done? */
	asked(type: Request["type"], target?: string): boolean {
		return this.settings.requests.some((r) => r.type === type && r.target === target);
	}

	/** Move something out of the vault's trash, back to where it was. */
	async restore(item: TrashItem) {
		const file = this.app.vault.getAbstractFileByPath(item.path);
		if (!file) {
			new Notice("That item is no longer in the trash.");
			return;
		}
		const target = normalizePath(item.from);
		if (this.app.vault.getAbstractFileByPath(target)) {
			new Notice(`Something is already at ${target}. Move it away first.`);
			return;
		}
		const folder = parentOf(target);
		if (folder !== null && this.app.vault.getAbstractFileByPath(folder) === null) {
			await this.app.vault.createFolder(folder);
		}
		await this.app.fileManager.renameFile(file, target);
		new Notice(`Restored ${target}`);
	}

	/** Change the settings: read the newest file first, so a change made on another device is kept. */
	async update(change: (settings: SyncSettings) => void) {
		if (!this.ready) {
			new Notice("rmObsidian has no report from the server yet, so settings cannot be changed.");
			return;
		}
		const text = await this.readText(SETTINGS_PATH);
		const latest = text === null ? null : parseSettings(text);
		const next = latest ?? this.settings;
		change(next);
		this.settings = next;
		await this.writeText(SETTINGS_PATH, this.serialize(next));
	}

	private serialize(settings: SyncSettings): string {
		const sorted = (choices: Choices) =>
			Object.fromEntries(Object.entries(choices).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)));
		return JSON.stringify({ ...settings, send: sorted(settings.send), import: sorted(settings.import) }, null, "\t") + "\n";
	}

	/** The file named `name` whatever the case of its letters, or null when no spelling of it is there. */
	private async readText(name: string): Promise<string | null> {
		const listed = findSpelling(this.vaultPaths(), name);
		const file = listed === null ? null : this.app.vault.getAbstractFileByPath(listed);
		if (file instanceof TFile) return this.app.vault.read(file);
		// on disk but not listed by Obsidian yet
		for (const path of spellings(name)) {
			if (await this.app.vault.adapter.exists(path)) return this.app.vault.adapter.read(path);
		}
		return null;
	}

	/**
	 * Writes the file named `name` where it is, under the spelling it has (the server renames it,
	 * never the plugin). A new file is made only after neither Obsidian's list nor the disk shows
	 * any spelling of it, and one that appears meanwhile is not written over. With `createOnly`,
	 * only a new file is made: one that is there under either spelling is left as it is. False
	 * when nothing was written.
	 */
	private async writeText(name: string, text: string, createOnly = false): Promise<boolean> {
		const onDisk = new Set<string>();
		for (const path of spellings(name)) {
			if (await this.app.vault.adapter.exists(path)) onDisk.add(path);
		}
		const to = writeTo(name, this.vaultPaths(), (path) => onDisk.has(path), createOnly);
		if (to.kind === "leave") return false;
		if (to.kind === "modify") {
			const file = this.app.vault.getAbstractFileByPath(to.path);
			if (file instanceof TFile) {
				await this.app.vault.modify(file, text);
				return true;
			}
		}
		if (to.kind !== "create") {
			await this.app.vault.adapter.write(to.path, text);
			return true;
		}
		const folder = parentOf(to.path);
		if (folder !== null && this.app.vault.getAbstractFileByPath(folder) === null) {
			await this.app.vault.createFolder(folder);
		}
		try {
			await this.app.vault.create(to.path, text);
			return true;
		} catch {
			// it appeared between the look and the write, from another device or the server: it is
			// kept, and read again with the next change
			new Notice("rmObsidian: the settings file arrived from another device just now; it was not written over.");
			return false;
		}
	}

	private vaultPaths(): string[] {
		return this.app.vault.getFiles().map((file) => file.path);
	}
}

/** The vault folder the server keeps for the reMarkable's notebooks, its trash, ink and its own two files. */
const REMARKABLE_DIR = "reMarkable";

class RmObsidianSettingTab extends PluginSettingTab {
	private open = false;
	private statusEl: HTMLElement | null = null;
	private waitingEl: HTMLElement | null = null;
	private bodyEl: HTMLElement | null = null;
	private drawnFor = "";
	private page: PageId | null = null;

	constructor(
		app: App,
		private plugin: RmObsidianPlugin,
	) {
		super(app, plugin);
	}

	display() {
		this.open = true;
		this.containerEl.empty();
		this.containerEl.addClass("rmobsidian-settings");
		this.statusEl = this.containerEl.createDiv({ cls: "rmobsidian-status" });
		this.waitingEl = this.containerEl.createDiv();
		this.bodyEl = this.containerEl.createDiv();
		this.drawnFor = "";
		this.refresh();
	}

	hide() {
		this.open = false;
	}

	/** Redraw what changed: the status always, the rest only when its contents differ. */
	refresh() {
		if (!this.open || !this.statusEl || !this.bodyEl) return;
		this.drawStatus(this.statusEl);
		if (this.waitingEl) this.drawWaiting(this.waitingEl);
		const { settings, status, ready } = this.plugin;
		// The status and the waiting cards belong to the front page only.
		this.statusEl.toggleClass("rmobsidian-hidden", this.page !== null);
		this.waitingEl?.toggleClass("rmobsidian-hidden", this.page !== null);
		const key = JSON.stringify([this.page, ready, settings, status?.remarkableFolders, status?.vaultFolders, status?.trash, status?.notSynced]);
		if (key !== this.drawnFor) {
			this.drawnFor = key;
			this.drawBody(this.bodyEl);
		}
	}

	private drawStatus(el: HTMLElement) {
		el.empty();
		delete el.dataset.mood;
		const status = this.plugin.status;
		const head = el.createDiv({ cls: "rmobsidian-status-head" });
		setIcon(head.createSpan({ cls: "rmobsidian-status-icon" }), ICON);
		const words = head.createDiv();
		if (!status) {
			words.createDiv({ cls: "rmobsidian-status-title", text: "Waiting for the server" });
			words.createDiv({
				cls: "rmobsidian-status-line",
				text: "No report has arrived in this vault yet. The server (rmfakecloud-rs with this vault connected) writes one within a few minutes, and LiveSync has to be running on this device to bring it here.",
			});
			return;
		}
		if (!this.plugin.ready) {
			words.createDiv({ cls: "rmobsidian-status-title", text: "Waiting for your settings" });
			words.createDiv({
				cls: "rmobsidian-status-line",
				text: "The server is running, but the settings saved from another device have not arrived here yet. They appear as soon as LiveSync has brought them.",
			});
			return;
		}
		const now = Date.now();
		const silent = now - Date.parse(status.time) > SILENT_AFTER_MS;
		let title = "Running";
		let mood = "ok";
		if (silent) {
			title = "No recent report from the server";
			mood = "warn";
		} else if (!status.ok) {
			title = "The last sync pass failed";
			mood = "warn";
		} else if (status.paused) {
			title = "Paused";
			mood = "paused";
		}
		el.dataset.mood = mood;
		words.createDiv({ cls: "rmobsidian-status-title", text: title });
		const version = status.server ? `, server ${status.server}` : "";
		words.createDiv({ cls: "rmobsidian-status-line", text: `Last report ${ago(status.time, now)}${version}` });
		const { notebooks, notes, asNotebook } = status.counts;
		const chips = el.createDiv({ cls: "rmobsidian-chips" });
		const chip = (count: number, label: string) => {
			const item = chips.createDiv({ cls: "rmobsidian-chip" });
			item.createSpan({ cls: "rmobsidian-chip-count", text: String(count) });
			item.createSpan({ text: label });
		};
		chip(notebooks, notebooks === 1 ? "notebook in this vault" : "notebooks in this vault");
		chip(notes, notes === 1 ? "note on the reMarkable" : "notes on the reMarkable");
		if (asNotebook > 0) chip(asNotebook, "open as a notebook");
		if (status.log.length > 0) {
			const details = el.createEl("details", { cls: "rmobsidian-log" });
			details.createEl("summary", { text: "Recent activity" });
			const lines = details.createDiv({ cls: "rmobsidian-log-lines" });
			for (const line of [...status.log].reverse()) lines.createDiv({ text: line });
		}
	}

	/** Removals the server is holding back until they are allowed here. */
	private drawWaiting(el: HTMLElement) {
		el.empty();
		this.drawConflicts(el);
		const waiting = this.plugin.status?.waiting;
		if (!waiting || !this.plugin.ready) return;
		const card = el.createDiv({ cls: "rmobsidian-waiting" });
		const head = card.createDiv({ cls: "rmobsidian-waiting-head" });
		setIcon(head.createSpan({ cls: "rmobsidian-waiting-icon" }), "alert-triangle");
		head.createDiv({ cls: "rmobsidian-waiting-title", text: `${waiting.count} removals are waiting for you` });
		card.createDiv({
			cls: "rmobsidian-status-line",
			text: "This many at once can mean a fault, such as the reMarkable being signed out, so nothing was removed. Allow it if you deleted or moved these yourself. If you did not, leave it: the list clears when the items are back.",
		});
		const details = card.createEl("details", { cls: "rmobsidian-log" });
		details.createEl("summary", { text: "Show what would be removed" });
		const lines = details.createDiv({ cls: "rmobsidian-log-lines" });
		for (const item of waiting.items) lines.createDiv({ text: item });
		if (waiting.count > waiting.items.length) lines.createDiv({ text: `and ${waiting.count - waiting.items.length} more` });
		const asked = this.plugin.asked("allow", waiting.id);
		new Setting(card).addButton((button) =>
			button
				.setButtonText(asked ? "Allowed, waiting for the server" : "Allow these removals")
				.setClass("mod-warning")
				.setDisabled(asked)
				.onClick(() => {
					void this.plugin.request({ type: "allow", target: waiting.id }).then(() => this.refresh());
				}),
		);
	}

	/** Notes changed on both sides, waiting for a choice. */
	private drawConflicts(el: HTMLElement) {
		const conflicts = (this.plugin.status?.conflicts ?? []).filter(
			(c) => this.app.vault.getAbstractFileByPath(c.copy) !== null,
		);
		if (conflicts.length === 0 || !this.plugin.ready) return;
		const card = el.createDiv({ cls: "rmobsidian-waiting" });
		const head = card.createDiv({ cls: "rmobsidian-waiting-head" });
		setIcon(head.createSpan({ cls: "rmobsidian-waiting-icon" }), "git-compare");
		head.createDiv({
			cls: "rmobsidian-waiting-title",
			text: conflicts.length === 1 ? "1 note was changed in both places" : `${conflicts.length} notes were changed in both places`,
		});
		card.createDiv({
			cls: "rmobsidian-status-line",
			text: "The same line was changed on the reMarkable and here. Each note holds the reMarkable's version for now, and yours is kept beside it.",
		});
		for (const conflict of conflicts) {
			const cut = conflict.note.lastIndexOf("/");
			const row = card.createDiv({ cls: "rmobsidian-conflict" });
			const where = row.createDiv({ cls: "rmobsidian-conflict-where" });
			where.createDiv({ cls: "rmobsidian-conflict-name", text: conflict.note.slice(cut + 1).replace(/\.md$/, "") });
			const folder = cut < 0 ? "Root" : conflict.note.slice(0, cut);
			where.createDiv({
				cls: "rmobsidian-status-line",
				text: `${folder} · ${ago(new Date(conflict.at * 1000).toISOString(), Date.now())}`,
			});
			const button = row.createEl("button", { cls: "mod-cta", text: "Compare" });
			button.addEventListener("click", () => {
				void this.plugin.compare(conflict, () => this.refresh());
			});
		}
	}

	private drawRemoving(el: HTMLElement) {
		const { settings, status } = this.plugin;
		if (!status) return;
		new Setting(el)
			.setName("When a synced copy is deleted")
			.setDesc("A copy is the document made from a note, or the notes made from a notebook. Switching a folder off, or deleting an original, always removes the copy.")
			.addDropdown((dropdown) =>
				dropdown
					.addOptions({
						keep: "Keep the original, stop syncing it",
						restore: "Bring the copy back",
						delete: "Delete the original too",
					})
					.setValue(settings.deletions.copyDeleted)
					.onChange((value) => {
						void this.plugin.update((s) => {
							s.deletions.copyDeleted = value as CopyDeleted;
						});
					}),
			);

		const days = status.trashDays;
		new Setting(el)
			.setName("How things are removed")
			.setDesc(`On the reMarkable, removed documents go to the reMarkable's own trash. In this vault, removed notes go to the Trash folder inside reMarkable, which is emptied after ${days} days.`)
			.addDropdown((dropdown) =>
				dropdown
					.addOptions({ trash: "Move to the trash", permanent: "Delete for good" })
					.setValue(settings.deletions.removal === "permanent" && settings.deletions.agreed ? "permanent" : "trash")
					.onChange((value) => {
						if (value !== "permanent") {
							void this.plugin.update((s) => {
								s.deletions.removal = "trash";
								s.deletions.agreed = false;
							});
							return;
						}
						new AgreeModal(
							this.app,
							"Delete for good?",
							[
								"With this on, anything removed is deleted at once, on the reMarkable and in this vault. There is no trash and no way to bring it back.",
								"Documents with your handwriting on them are still kept, and large removals still wait for your OK.",
							],
							"I understand that removed notes and documents cannot be brought back.",
							"Delete for good from now on",
							(agreed) => {
								if (agreed) {
									void this.plugin.update((s) => {
										s.deletions.removal = "permanent";
										s.deletions.agreed = true;
									});
								} else {
									dropdown.setValue("trash");
								}
							},
						).open();
					}),
			);

		const trash = status.trash;
		const inVault = trash.filter((t) => t.where === "vault").length;
		const trashRow = new Setting(el)
			.setName("Trash in this vault")
			.setDesc(trash.length === 0 ? "Empty" : inVault === 1 ? "1 item" : `${inVault} items`);
		if (trash.length > 0) {
			trashRow.addButton((button) => button.setButtonText("Show").onClick(() => this.showTrash()));
		}

		const stopped = status.notSynced;
		const stoppedRow = new Setting(el)
			.setName("No longer synced")
			.setDesc(stopped.length === 0 ? "Nothing. Items land here when their copy is deleted and the original is kept." : `${stopped.length} kept on one side only`);
		if (stopped.length > 0) {
			stoppedRow.addButton((button) => button.setButtonText("Show").onClick(() => this.showStopped()));
		}
	}

	private showTrash() {
		const lines = (): Line[] =>
			(this.plugin.status?.trash ?? []).map((item) => {
				const left = Math.max(0, Math.ceil((this.plugin.status?.trashDays ?? 30) - (Date.now() / 1000 - item.at) / 86400));
				const until = left === 1 ? "1 day left" : `${left} days left`;
				if (item.where === "remarkable") {
					return { title: item.from, detail: `On the reMarkable, in ${parentOf(item.path) ?? "Trash"}. ${until}. To restore it, move it out of that folder on the reMarkable.` };
				}
				const gone = this.app.vault.getAbstractFileByPath(item.path) === null;
				return {
					title: item.from,
					detail: gone ? "Restored or moved away." : `In this vault. ${until}.`,
					action: gone ? undefined : { label: "Restore", run: () => this.plugin.restore(item) },
				};
			});
		const asked = this.plugin.asked("emptyTrash");
		new ListModal(
			this.app,
			"Trash",
			"What was removed from this vault and has not been deleted yet. Documents removed from the reMarkable are in the reMarkable's own trash.",
			lines,
			asked ? undefined : { label: "Empty the trash now", warning: true, run: () => this.plugin.request({ type: "emptyTrash" }) },
		).open();
	}

	private showStopped() {
		const lines = (): Line[] =>
			(this.plugin.status?.notSynced ?? []).map((item) => {
				const asked = this.plugin.asked("resume", item.target);
				return {
					title: item.name,
					detail: asked
						? "Asked for. It syncs again at the server's next pass."
						: item.archived
							? "Its document is in the server's Archive. The note is kept here; Sync again sends a new copy."
							: item.kind === "note"
							? "Its document was deleted on the reMarkable. The note is kept here."
							: "Its notes were deleted in this vault. The notebook is kept on the reMarkable.",
					action: asked ? undefined : { label: "Sync again", run: () => this.plugin.request({ type: "resume", kind: item.kind, target: item.target }) },
				};
			});
		new ListModal(this.app, "No longer synced", "Items kept on one side after their copy was deleted on the other.", lines).open();
	}

	/**
	 * A titled group of settings. Obsidian 1.11 and newer draw it as one card; older
	 * versions get a heading with the rows under it.
	 */
	private group(el: HTMLElement, heading: string): HTMLElement {
		if (requireApiVersion("1.11.0")) {
			const group = new SettingGroup(el);
			if (heading !== "") group.setHeading(heading);
			return group.listEl;
		}
		if (heading !== "") new Setting(el).setName(heading).setHeading();
		return el.createDiv();
	}

	/**
	 * The front page. What is used most sits here directly: pause, the two folder choosers,
	 * and the one setting for changes made in both places. Areas with several settings are
	 * rows that open their own page, like the settings of a phone.
	 */
	private drawMenu(el: HTMLElement) {
		const { settings, status } = this.plugin;
		if (!status) return;
		this.rowsSync(this.group(el, ""), settings, status);
		this.rowsConflicts(this.group(el, ""), settings);

		const list = this.group(el, "");
		const onOff = (on: boolean) => (on ? "on" : "off");
		const pages: { id: PageId; icon: string; summary: string }[] = [
			{
				id: "notes",
				icon: "file-text",
				summary: `Text size ${settings.pdf.textSize}, handwriting comes back ${onOff(settings.ink.bringBack)}, edits here change the reMarkable ${onOff(settings.notebooks.writeBack)}, page images ${onOff(settings.notebooks.pageImages)}`,
			},
			{
				id: "removing",
				icon: "trash-2",
				summary: `${settings.deletions.removal === "permanent" && settings.deletions.agreed ? "Deleted for good" : "Moved to the trash"}, ${status.trash.filter((t) => t.where === "vault").length} in the trash, ${status.notSynced.length} no longer synced`,
			},
		];
		for (const page of pages) {
			const row = new Setting(list).setName(PAGES[page.id]).setDesc(page.summary);
			row.settingEl.addClass("rmobsidian-nav");
			const icon = createSpan({ cls: "rmobsidian-nav-icon" });
			setIcon(icon, page.icon);
			row.settingEl.prepend(icon);
			row.addExtraButton((button) => button.setIcon("chevron-right").setTooltip(`Open ${PAGES[page.id]}`));
			row.settingEl.addEventListener("click", () => this.go(page.id));
		}
	}

	private go(page: PageId | null) {
		this.page = page;
		this.drawnFor = "";
		this.refresh();
		this.containerEl.scrollTop = 0;
	}

	private drawBody(el: HTMLElement) {
		el.empty();
		const { settings, status, ready } = this.plugin;
		if (!ready || !status) return;
		if (this.page === null) {
			this.drawMenu(el);
			return;
		}
		const back = el.createDiv({ cls: "rmobsidian-back" });
		const button = back.createEl("button", { cls: "clickable-icon rmobsidian-back-button" });
		setIcon(button.createSpan(), "chevron-left");
		button.createSpan({ text: "Back" });
		button.addEventListener("click", () => this.go(null));
		back.createDiv({ cls: "rmobsidian-page-title", text: PAGES[this.page] });
		if (this.page === "notes") {
			this.rowsNotes(this.group(el, "Notes on the reMarkable"), settings);
			this.rowsNotebooks(this.group(el, "Notebooks in this vault"), settings);
			this.rowsDisplay(this.group(el, "In this app"), settings);
		} else {
			this.drawRemoving(this.group(el, ""));
		}
	}

	private rowsSync(sync: HTMLElement, settings: SyncSettings, status: ServerStatus) {
		new Setting(sync)
			.setName("Pause everything")
			.setDesc("Nothing is sent to the reMarkable or brought into this vault until you turn this off. Use it while you reorganize folders.")
			.addToggle((toggle) =>
				toggle.setValue(settings.paused).onChange((value) => {
					void this.plugin.update((s) => {
						s.paused = value;
					});
				}),
			);
		this.folderRow(
			sync,
			"send",
			"Send to the reMarkable",
			"Notes in the chosen vault folders arrive on the reMarkable as documents, in its folder named Obsidian. A subfolder follows its parent until you choose for it.",
			status.vaultFolders,
		);
		this.folderRow(
			sync,
			"import",
			"Bring into this vault",
			"Notebooks in the chosen reMarkable folders become notes in the folder named reMarkable. Switching a folder off never deletes what is already here.",
			status.remarkableFolders,
		);

	}

	private rowsNotes(notes: HTMLElement, settings: SyncSettings) {
		new Setting(notes)
			.setName("Text size")
			.setDesc("How large the text of a sent note is drawn. Changing this redraws every sent note; what you wrote on a note stays on its pages.")
			.addDropdown((dropdown) =>
				dropdown
					.addOptions({ small: "Small", medium: "Medium", large: "Large" })
					.setValue(settings.pdf.textSize)
					.onChange((value) => {
						void this.plugin.update((s) => {
							s.pdf.textSize = value as TextSize;
						});
					}),
			);
		new Setting(notes)
			.setName("Bring handwriting back")
			.setDesc("Pages you write or highlight on are shown at the end of the same note, under Handwriting.")
			.addToggle((toggle) =>
				toggle.setValue(settings.ink.bringBack).onChange((value) => {
					void this.plugin.update((s) => {
						s.ink.bringBack = value;
					});
				}),
			);

	}

	private rowsDisplay(display: HTMLElement, settings: SyncSettings) {
		new Setting(display)
			.setName("Show list numbers as the reMarkable does")
			.setDesc("The reMarkable starts a numbered list again at 1 after any line that is not a list item, where this app carries on counting. With this on, notes that sync show the reMarkable's numbers, while you edit and in reading view. Only the display changes: the notes keep the numbers you typed, and while you edit, the line your cursor is on shows them.")
			.addToggle((toggle) =>
				toggle.setValue(settings.display.remarkableNumbers).onChange((value) => {
					void this.plugin.update((s) => {
						s.display.remarkableNumbers = value;
					}).then(() => this.plugin.redrawReading());
				}),
			);
	}

	private rowsNotebooks(notebooks: HTMLElement, settings: SyncSettings) {
		new Setting(notebooks)
			.setName("Let edits here change the reMarkable")
			.setDesc("When you edit the text of a page note, the typed text on that reMarkable page changes too. Handwriting is never touched.")
			.addToggle((toggle) =>
				toggle.setValue(settings.notebooks.writeBack).onChange((value) => {
					void this.plugin.update((s) => {
						s.notebooks.writeBack = value;
					});
				}),
			);
		new Setting(notebooks)
			.setName("Page images for typed pages")
			.setDesc("Each page note shows the page as an image above its text. Turn this off to keep only the text of typed pages; pages with handwriting always keep their image.")
			.addToggle((toggle) =>
				toggle.setValue(settings.notebooks.pageImages).onChange((value) => {
					void this.plugin.update((s) => {
						s.notebooks.pageImages = value;
					});
				}),
			);

	}

	private rowsConflicts(conflicts: HTMLElement, settings: SyncSettings) {
		new Setting(conflicts)
			.setName("When a note is changed on the reMarkable and here")
			.setDesc("This is about changes made before the two could sync, for example while the reMarkable was offline. Asking keeps both versions for you to compare. Joining keeps both sets of changes when they are in different places, and only the same place changed twice is left to decide.")
			.addDropdown((dropdown) =>
				dropdown
					.addOptions({
						ask: "Always ask me",
						join: "Join what can be joined, ask about the rest",
						remarkable: "Join, and the reMarkable wins the rest",
						obsidian: "Join, and this vault wins the rest",
					})
					.setValue(settings.conflicts.mode)
					.onChange((value) => {
						void this.plugin.update((s) => {
							s.conflicts.mode = value as ConflictMode;
						});
					}),
			);

	}

	private folderRow(el: HTMLElement, kind: FolderKind, name: string, explain: string, folders: string[]) {
		const rootHint = kind === "send" ? "Notes that are in no folder" : "Notebooks that are in no folder";
		const row = new Setting(el).setName(name).setDesc(summary(this.plugin.settings[kind], folders));
		row.settingEl.addClass("rmobsidian-folder-row");
		row.addButton((button) =>
			button.setButtonText("Choose folders").onClick(() => {
				new FolderModal(this.app, name, explain, rootHint, folders, this.plugin.settings[kind], (choices) =>
					this.change(kind, choices),
				).open();
			}),
		);
	}

	private async change(kind: FolderKind, choices: Choices) {
		await this.plugin.update((s) => {
			s[kind] = { ...choices };
		});
		this.refresh();
	}
}
