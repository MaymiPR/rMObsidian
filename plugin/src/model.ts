// The two files rmObsidian keeps in the vault, and the rules for reading them.
//
// The plugin writes the settings file and only reads the status file; rmObsidian Server
// does the opposite. Neither side ever writes the other's file, so the two cannot overwrite
// each other. LiveSync carries both files between this device and the server. Both are found
// whatever the case of their names (spelling.ts): before the project's rename they were
// "rMObsidian settings.json" and "rMObsidian status.json".

export const SETTINGS_PATH = "reMarkable/rmObsidian settings.json";
export const STATUS_PATH = "reMarkable/rmObsidian status.json";

export type TextSize = "small" | "medium" | "large";
export type Choices = Record<string, boolean>;
export type CopyDeleted = "keep" | "restore" | "delete";
export type Removal = "trash" | "permanent";

/** Something the plugin asks the server to do once. The server reports the id as done. */
export interface Request {
	id: string;
	type: "allow" | "resume" | "emptyTrash" | "switch" | "archive";
	target?: string;
	kind?: "note" | "notebook";
	to?: "notebook" | "pdf";
}

export type ConflictMode = "ask" | "join" | "remarkable" | "obsidian";

/** The same text changed on both sides: the note holds the reMarkable's version, the copy yours. */
export interface Conflict {
	id: string;
	note: string;
	copy: string;
	at: number;
}

export interface TrashItem {
	id: string;
	where: "remarkable" | "vault";
	path: string;
	from: string;
	at: number;
}

export interface NotSynced {
	kind: "note" | "notebook";
	target: string;
	name: string;
	/** its copy was put in the server's archive (rmfakecloud) */
	archived: boolean;
}

export interface Waiting {
	id: string;
	count: number;
	items: string[];
}

export interface SyncSettings {
	version: 1;
	paused: boolean;
	/** Vault folder to its choice. Only folders chosen by hand are listed. */
	send: Choices;
	/** reMarkable folder to its choice ("" is the top level). Only folders chosen by hand. */
	import: Choices;
	pdf: { textSize: TextSize };
	notebooks: { writeBack: boolean; pageImages: boolean };
	ink: { bringBack: boolean };
	conflicts: { mode: ConflictMode };
	/** How notes are shown in this app. The server does not read this. */
	display: { remarkableNumbers: boolean };
	deletions: { copyDeleted: CopyDeleted; removal: Removal; agreed: boolean };
	requests: Request[];
}

export interface ServerStatus {
	server: string;
	ok: boolean;
	paused: boolean;
	settingsFrom: "file" | "note";
	remarkableFolders: string[];
	vaultFolders: string[];
	choices: { send: Choices; import: Choices };
	counts: { notebooks: number; notes: number; asNotebook: number };
	time: string;
	log: string[];
	waiting: Waiting | null;
	trash: TrashItem[];
	notSynced: NotSynced[];
	done: string[];
	trashDays: number;
	conflicts: Conflict[];
	asNotebook: string[];
}

export function defaultSettings(): SyncSettings {
	return {
		version: 1,
		paused: false,
		send: {},
		import: {},
		pdf: { textSize: "medium" },
		notebooks: { writeBack: true, pageImages: true },
		ink: { bringBack: true },
		conflicts: { mode: "ask" },
		display: { remarkableNumbers: false },
		deletions: { copyDeleted: "keep", removal: "trash", agreed: false },
		requests: [],
	};
}

function isRecord(value: unknown): value is Record<string, unknown> {
	return typeof value === "object" && value !== null && !Array.isArray(value);
}

function choices(value: unknown): Choices {
	const out: Choices = {};
	if (isRecord(value)) {
		for (const [path, on] of Object.entries(value)) {
			if (typeof on === "boolean") out[path] = on;
		}
	}
	return out;
}

function strings(value: unknown): string[] {
	return Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : [];
}

function count(value: unknown): number {
	return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

/** Settings from the file's text. Anything missing or of the wrong kind takes its default. */
export function parseSettings(text: string): SyncSettings | null {
	let data: unknown;
	try {
		data = JSON.parse(text);
	} catch {
		return null;
	}
	if (!isRecord(data)) return null;
	const out = defaultSettings();
	out.paused = data.paused === true;
	out.send = choices(data.send);
	out.import = choices(data.import);
	if (isRecord(data.pdf)) {
		const size = data.pdf.textSize;
		if (size === "small" || size === "medium" || size === "large") out.pdf.textSize = size;
	}
	if (isRecord(data.notebooks)) {
		if (typeof data.notebooks.writeBack === "boolean") out.notebooks.writeBack = data.notebooks.writeBack;
		if (typeof data.notebooks.pageImages === "boolean") out.notebooks.pageImages = data.notebooks.pageImages;
	}
	if (isRecord(data.conflicts)) {
		const mode = data.conflicts.mode;
		if (mode === "ask" || mode === "join" || mode === "remarkable" || mode === "obsidian") out.conflicts.mode = mode;
	}
	if (isRecord(data.ink) && typeof data.ink.bringBack === "boolean") {
		out.ink.bringBack = data.ink.bringBack;
	}
	if (isRecord(data.display) && typeof data.display.remarkableNumbers === "boolean") {
		out.display.remarkableNumbers = data.display.remarkableNumbers;
	}
	if (isRecord(data.deletions)) {
		const { copyDeleted, removal, agreed } = data.deletions;
		if (copyDeleted === "keep" || copyDeleted === "restore" || copyDeleted === "delete") out.deletions.copyDeleted = copyDeleted;
		if (removal === "trash" || removal === "permanent") out.deletions.removal = removal;
		out.deletions.agreed = agreed === true;
	}
	if (Array.isArray(data.requests)) {
		for (const item of data.requests as unknown[]) {
			if (!isRecord(item) || typeof item.id !== "string") continue;
			const { type, target, kind, to } = item;
			if (type !== "allow" && type !== "resume" && type !== "emptyTrash" && type !== "switch" && type !== "archive") continue;
			const request: Request = { id: item.id, type };
			if (to === "notebook" || to === "pdf") request.to = to;
			if (typeof target === "string") request.target = target;
			if (kind === "note" || kind === "notebook") request.kind = kind;
			out.requests.push(request);
		}
	}
	return out;
}

export function parseStatus(text: string): ServerStatus | null {
	let data: unknown;
	try {
		data = JSON.parse(text);
	} catch {
		return null;
	}
	if (!isRecord(data)) return null;
	const given = isRecord(data.choices) ? data.choices : {};
	const counts = isRecord(data.counts) ? data.counts : {};
	return {
		server: typeof data.server === "string" ? data.server : "",
		ok: data.ok !== false,
		paused: data.paused === true,
		settingsFrom: data.settingsFrom === "file" ? "file" : "note",
		remarkableFolders: strings(data.remarkableFolders),
		vaultFolders: strings(data.vaultFolders),
		choices: { send: choices(given.send), import: choices(given.import) },
		counts: {
			notebooks: count(counts.notebooks),
			notes: count(counts.notes),
			asNotebook: count(counts.asNotebook),
		},
		time: typeof data.time === "string" ? data.time : "",
		log: strings(data.log),
		waiting: parseWaiting(data.waiting),
		trash: parseTrash(data.trash),
		notSynced: parseNotSynced(data.notSynced),
		done: strings(data.done),
		trashDays: count(data.trashDays) || 30,
		conflicts: parseConflicts(data.conflicts),
		asNotebook: strings(data.asNotebook),
	};
}

function parseConflicts(value: unknown): Conflict[] {
	const out: Conflict[] = [];
	if (!Array.isArray(value)) return out;
	for (const item of value as unknown[]) {
		if (!isRecord(item) || typeof item.id !== "string" || typeof item.note !== "string" || typeof item.copy !== "string") continue;
		out.push({ id: item.id, note: item.note, copy: item.copy, at: count(item.at) });
	}
	return out;
}

export interface DiffLine {
	side: "both" | "remarkable" | "obsidian";
	text: string;
}

/** Line by line: what the two versions share, and what only one of them has. */
export function diffLines(remarkable: string, obsidian: string): DiffLine[] {
	const a = remarkable.split("\n");
	const b = obsidian.split("\n");
	// Longest common subsequence, by table. Notes are short; a very long pair is shown whole.
	if (a.length * b.length > 4_000_000) {
		return [...a.map((text): DiffLine => ({ side: "remarkable", text })), ...b.map((text): DiffLine => ({ side: "obsidian", text }))];
	}
	const width = b.length + 1;
	const table = new Uint32Array((a.length + 1) * width);
	for (let i = a.length - 1; i >= 0; i--) {
		for (let j = b.length - 1; j >= 0; j--) {
			table[i * width + j] =
				a[i] === b[j] ? (table[(i + 1) * width + j + 1] ?? 0) + 1 : Math.max(table[(i + 1) * width + j] ?? 0, table[i * width + j + 1] ?? 0);
		}
	}
	const out: DiffLine[] = [];
	let i = 0;
	let j = 0;
	while (i < a.length && j < b.length) {
		if (a[i] === b[j]) {
			out.push({ side: "both", text: a[i] ?? "" });
			i++;
			j++;
		} else if ((table[(i + 1) * width + j] ?? 0) >= (table[i * width + j + 1] ?? 0)) {
			out.push({ side: "remarkable", text: a[i++] ?? "" });
		} else {
			out.push({ side: "obsidian", text: b[j++] ?? "" });
		}
	}
	while (i < a.length) out.push({ side: "remarkable", text: a[i++] ?? "" });
	while (j < b.length) out.push({ side: "obsidian", text: b[j++] ?? "" });
	return out;
}

export interface Row {
	kind: "same" | "changed" | "remarkable" | "obsidian";
	remarkable: string | null;
	obsidian: string | null;
}

/** The two versions as rows for two columns: a changed line sits beside what it became. */
export function sideBySide(remarkable: string, obsidian: string): Row[] {
	const rows: Row[] = [];
	let left: string[] = [];
	let right: string[] = [];
	const flush = () => {
		const paired = Math.min(left.length, right.length);
		for (let k = 0; k < paired; k++) rows.push({ kind: "changed", remarkable: left[k] ?? "", obsidian: right[k] ?? "" });
		for (const text of left.slice(paired)) rows.push({ kind: "remarkable", remarkable: text, obsidian: null });
		for (const text of right.slice(paired)) rows.push({ kind: "obsidian", remarkable: null, obsidian: text });
		left = [];
		right = [];
	};
	for (const line of diffLines(remarkable, obsidian)) {
		if (line.side === "remarkable") left.push(line.text);
		else if (line.side === "obsidian") right.push(line.text);
		else {
			flush();
			rows.push({ kind: "same", remarkable: line.text, obsidian: line.text });
		}
	}
	flush();
	return rows;
}

export interface Piece {
	text: string;
	differs: boolean;
}

/** One line of a changed pair, cut into words, with the words the other line lacks marked. */
export function wordPieces(line: string, other: string): Piece[] {
	const cut = (text: string) => text.match(/\s+|[^\s]+/g) ?? [];
	const a = cut(line);
	const b = cut(other);
	const width = b.length + 1;
	const table = new Uint16Array((a.length + 1) * width);
	for (let i = a.length - 1; i >= 0; i--) {
		for (let j = b.length - 1; j >= 0; j--) {
			table[i * width + j] =
				a[i] === b[j] ? (table[(i + 1) * width + j + 1] ?? 0) + 1 : Math.max(table[(i + 1) * width + j] ?? 0, table[i * width + j + 1] ?? 0);
		}
	}
	const out: Piece[] = [];
	const push = (text: string, differs: boolean) => {
		const last = out[out.length - 1];
		if (last && last.differs === differs) last.text += text;
		else out.push({ text, differs });
	};
	let i = 0;
	let j = 0;
	while (i < a.length) {
		if (j < b.length && a[i] === b[j]) {
			push(a[i] ?? "", false);
			i++;
			j++;
		} else if (j < b.length && (table[i * width + j + 1] ?? 0) > (table[(i + 1) * width + j] ?? 0)) {
			j++;
		} else {
			push(a[i] ?? "", (a[i] ?? "").trim() !== "");
			i++;
		}
	}
	return out;
}

function parseWaiting(value: unknown): Waiting | null {
	if (!isRecord(value) || typeof value.id !== "string") return null;
	return { id: value.id, count: count(value.count), items: strings(value.items) };
}

function parseTrash(value: unknown): TrashItem[] {
	const out: TrashItem[] = [];
	if (!Array.isArray(value)) return out;
	for (const item of value as unknown[]) {
		if (!isRecord(item) || typeof item.id !== "string" || typeof item.path !== "string") continue;
		out.push({
			id: item.id,
			where: item.where === "remarkable" ? "remarkable" : "vault",
			path: item.path,
			from: typeof item.from === "string" ? item.from : item.path,
			at: count(item.at),
		});
	}
	return out;
}

function parseNotSynced(value: unknown): NotSynced[] {
	const out: NotSynced[] = [];
	if (!Array.isArray(value)) return out;
	for (const item of value as unknown[]) {
		if (!isRecord(item) || typeof item.target !== "string") continue;
		out.push({
			kind: item.kind === "notebook" ? "notebook" : "note",
			target: item.target,
			name: typeof item.name === "string" ? item.name : item.target,
			archived: item.archived === true,
		});
	}
	return out;
}

/** The parent folder that a folder follows, or null for a top-level folder. */
export function parentOf(path: string): string | null {
	const cut = path.lastIndexOf("/");
	return cut < 0 ? null : path.slice(0, cut);
}

/**
 * Does this folder sync? Its own choice counts first, then the nearest parent folder's,
 * and with neither it does not. rmObsidian Server applies the same rule.
 */
export function isOn(explicit: Choices, path: string): boolean {
	let at: string | null = path;
	while (at !== null) {
		const own = explicit[at];
		if (own !== undefined) return own;
		at = parentOf(at);
	}
	return false;
}

/** Folders in the order a tree shows them: each parent directly above its children. */
export function treeOrder(paths: string[]): string[] {
	const key = (p: string) => p.toLowerCase().split("/").join("\u0000");
	return [...new Set(paths)].sort((a, b) => (key(a) < key(b) ? -1 : key(a) > key(b) ? 1 : 0));
}

/** "3 minutes ago" for a time the server reported. */
export function ago(iso: string, now: number): string {
	const then = Date.parse(iso);
	if (Number.isNaN(then)) return "at an unknown time";
	const seconds = Math.max(0, Math.round((now - then) / 1000));
	if (seconds < 60) return "less than a minute ago";
	const minutes = Math.round(seconds / 60);
	if (minutes < 60) return minutes === 1 ? "1 minute ago" : `${minutes} minutes ago`;
	const hours = Math.round(minutes / 60);
	if (hours < 48) return hours === 1 ? "1 hour ago" : `${hours} hours ago`;
	const days = Math.round(hours / 24);
	return `${days} days ago`;
}

/** How long without a report before the server counts as silent (its heartbeat is 5 minutes). */
export const SILENT_AFTER_MS = 15 * 60 * 1000;

export interface ShownNumber {
	/** Where the typed number sits in its line (character offsets). */
	from: number;
	to: number;
	typed: number;
	/** The number the reMarkable shows for this item. */
	remarkable: number;
	/** How deep the item is: 0, 1 or 2. */
	level: number;
	/** What the reMarkable writes for it: "3" at the first level, "c" at the second, "iii" at the third. */
	label: string;
}

/** A number as the reMarkable writes it at a list level: 1, then a, then i. */
export function listLabel(n: number, level: number): string {
	const value = Math.max(1, Math.floor(n));
	if (level % 3 === 0) return String(value);
	if (level % 3 === 1) {
		let rest = value;
		let out = "";
		while (rest > 0) {
			rest -= 1;
			out = String.fromCharCode(97 + (rest % 26)) + out;
			rest = Math.floor(rest / 26);
		}
		return out;
	}
	const romans: [number, string][] = [[1000, "m"], [900, "cm"], [500, "d"], [400, "cd"], [100, "c"], [90, "xc"], [50, "l"], [40, "xl"], [10, "x"], [9, "ix"], [5, "v"], [4, "iv"], [1, "i"]];
	let rest = Math.min(value, 3999);
	let out = "";
	for (const [size, letters] of romans) {
		while (rest >= size) {
			out += letters;
			rest -= size;
		}
	}
	return out;
}

/**
 * The numbers the reMarkable shows for the numbered items of a text, one entry per line
 * (null for lines that are not numbered items).
 *
 * The reMarkable stores "a numbered item", not its number, and counts as it draws: a list ends
 * at the first line that is not a list item, a deeper item leaves the outer count alone, and
 * an empty line ends everything. rmObsidian Server reads pages by the same rule.
 */
export function remarkableNumbers(lines: string[]): (ShownNumber | null)[] {
	const out: (ShownNumber | null)[] = [];
	const counters = new Map<number, number>();
	const dropFrom = (level: number) => {
		for (const key of [...counters.keys()]) if (key >= level) counters.delete(key);
	};
	const levelOf = (space: string) => {
		const tabs = space.split("\t").length - 1;
		const spaces = space.length - tabs;
		return Math.min(2, tabs + (spaces >= 4 ? Math.floor(spaces / 4) : Math.floor(spaces / 2)));
	};
	let inFrontMatter = lines[0]?.trim() === "---";
	for (let i = 0; i < lines.length; i++) {
		const line = lines[i] ?? "";
		if (inFrontMatter) {
			if (i > 0 && line.trim() === "---") inFrontMatter = false;
			out.push(null);
			continue;
		}
		if (line.trim() === "") {
			counters.clear();
			out.push(null);
			continue;
		}
		const numbered = /^([\t ]*)(\d+)[.)] /.exec(line);
		if (numbered) {
			const level = levelOf(numbered[1] ?? "");
			const next = (counters.get(level) ?? 0) + 1;
			dropFrom(level + 1);
			counters.set(level, next);
			const from = (numbered[1] ?? "").length;
			const digits = numbered[2] ?? "";
			out.push({ from, to: from + digits.length, typed: Number(digits), remarkable: next, level, label: listLabel(next, level) });
			continue;
		}
		const bullet = /^([\t ]*)[-*+] /.exec(line);
		dropFrom(bullet ? levelOf(bullet[1] ?? "") : 0);
		out.push(null);
	}
	return out;
}
