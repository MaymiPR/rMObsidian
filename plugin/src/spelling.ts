// The two files' names whatever the case of their letters.
//
// The files were named "rMObsidian settings.json" and "rMObsidian status.json" before the
// project's rename. The server gives them the new spelling, once; the plugin never renames
// them. LiveSync by default ignores letter case, so both spellings are one document there and
// on a Windows or macOS disk one file; a device can keep the old spelling a while, and an
// older plugin can write it back. So the plugin finds a file whatever its case, writes to the
// one that is there, and makes a new one only when no spelling of it is there at all.

/** The file named `name` among `paths` whatever its case: `name` itself first. */
export function findSpelling(paths: Iterable<string>, name: string): string | null {
	const low = name.toLowerCase();
	let other: string | null = null;
	for (const path of paths) {
		if (path === name) return name;
		if (other === null && path.toLowerCase() === low) other = path;
	}
	return other;
}

/** The spellings a file of `name` can have on disk: `name` and the one from before the rename. */
export function spellings(name: string): string[] {
	const old = name.replace("rmObsidian", "rMObsidian");
	return old === name ? [name] : [name, old];
}

/** How a write reaches the file named `name`. */
export type WriteTo =
	/** the file Obsidian lists, under the spelling it has */
	| { kind: "modify"; path: string }
	/** a file on disk Obsidian does not list yet */
	| { kind: "write"; path: string }
	/** no spelling of it anywhere: a new file, under the new spelling */
	| { kind: "create"; path: string }
	/** only a new file was asked for, and one is there: nothing is written */
	| { kind: "leave"; path: string };

/**
 * Where a write of the file named `name` goes. `listed` is what Obsidian lists; `onDisk`, for
 * each spelling of the name, whether the disk holds a file there (a disk that ignores case
 * answers yes for both). A new file is made only when neither the list nor the disk has any
 * spelling of it. With `createOnly` (the first run's defaults), a file that is there is left.
 */
export function writeTo(name: string, listed: Iterable<string>, onDisk: (path: string) => boolean, createOnly = false): WriteTo {
	const found = findSpelling(listed, name);
	const there = found ?? spellings(name).find(onDisk) ?? null;
	if (there !== null && createOnly) return { kind: "leave", path: there };
	if (found !== null) return { kind: "modify", path: found };
	if (there !== null) return { kind: "write", path: there };
	return { kind: "create", path: name };
}
