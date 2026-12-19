import { App, Modal, Setting, setIcon } from "obsidian";
import { Choices, isOn, parentOf, treeOrder } from "./model";

const ROOT_NAME = "Root";

/** "Projects, Reading and 2 more" for the folders that are switched on by hand or by a parent. */
export function summary(explicit: Choices, folders: string[]): string {
	const all = ["", ...treeOrder(folders)];
	// A folder whose parent is on is covered by the parent's name; list only the top of each branch.
	const tops = all.filter((path) => {
		if (!isOn(explicit, path)) return false;
		const parent = path === "" ? null : parentOf(path);
		return parent === null || !isOn(explicit, parent);
	});
	if (tops.length === 0) return "Nothing chosen yet";
	const names = tops.map((path) => (path === "" ? ROOT_NAME : path));
	const shown = names.slice(0, 3).join(", ");
	return names.length > 3 ? `${shown} and ${names.length - 3} more` : shown;
}

interface Node {
	path: string;
	name: string;
	children: Node[];
}

function buildTree(folders: string[]): Node[] {
	const byPath = new Map<string, Node>();
	const top: Node[] = [];
	for (const path of treeOrder(folders)) {
		const node: Node = { path, name: path.split("/").pop() ?? path, children: [] };
		byPath.set(path, node);
		const parent = parentOf(path);
		const above = parent === null ? undefined : byPath.get(parent);
		if (above) above.children.push(node);
		else top.push(node);
	}
	return top;
}

/**
 * A window with the folder tree for one direction. Nothing is saved until Save is pressed,
 * because switching a folder off has effects on the reMarkable that should not happen by a slip.
 */
export class FolderModal extends Modal {
	private draft: Choices;
	private expanded = new Set<string>();
	private filter = "";
	private treeEl: HTMLElement | null = null;
	private countEl: HTMLElement | null = null;
	/** The folders as a tree: they do not change while the window is open. */
	private tree: Node[];

	constructor(
		app: App,
		private heading: string,
		private explain: string,
		private rootHint: string,
		private folders: string[],
		current: Choices,
		private save: (choices: Choices) => Promise<void>,
	) {
		super(app);
		this.draft = { ...current };
		this.tree = buildTree(folders);
		// Open every branch that holds a choice of its own, so nothing chosen is hidden.
		for (const path of Object.keys(current)) {
			for (let at = parentOf(path); at !== null; at = parentOf(at)) this.expanded.add(at);
		}
	}

	onOpen() {
		this.modalEl.addClass("rmobsidian-folder-modal");
		this.titleEl.setText(this.heading);
		const el = this.contentEl;
		el.empty();
		el.createEl("p", { cls: "rmobsidian-modal-explain", text: this.explain });

		const search = el.createEl("input", { cls: "rmobsidian-search", type: "search", placeholder: "Filter folders" });
		search.addEventListener("input", () => {
			this.filter = search.value.trim().toLowerCase();
			this.drawTree();
		});

		this.treeEl = el.createDiv({ cls: "rmobsidian-tree" });
		this.drawTree();

		const foot = el.createDiv({ cls: "rmobsidian-modal-foot" });
		this.countEl = foot.createDiv({ cls: "rmobsidian-count" });
		this.drawCount();
		new Setting(foot)
			.addButton((button) => button.setButtonText("Cancel").onClick(() => this.close()))
			.addButton((button) =>
				button
					.setButtonText("Save")
					.setCta()
					.onClick(() => {
						void this.save(this.draft).then(() => this.close());
					}),
			);
	}

	onClose() {
		this.contentEl.empty();
	}

	private drawCount() {
		const on = this.folders.filter((path) => isOn(this.draft, path)).length;
		const total = this.folders.length;
		const root = isOn(this.draft, "") ? `, plus ${ROOT_NAME}` : "";
		this.countEl?.setText(`${on} of ${total} folders on${root}`);
	}

	private matches(node: Node): boolean {
		if (this.filter === "") return true;
		return node.path.toLowerCase().includes(this.filter) || node.children.some((child) => this.matches(child));
	}

	private drawTree() {
		const el = this.treeEl;
		if (!el) return;
		el.empty();
		this.drawRow(el, { path: "", name: ROOT_NAME, children: [] }, 0, this.rootHint);
		const top = this.tree.filter((node) => this.matches(node));
		for (const node of top) this.drawNode(el, node, 0);
		if (top.length === 0 && this.filter !== "") {
			el.createDiv({ cls: "rmobsidian-tree-empty", text: "No folder matches." });
		}
	}

	private drawNode(el: HTMLElement, node: Node, depth: number) {
		const open = this.filter !== "" || this.expanded.has(node.path);
		this.drawRow(el, node, depth, null);
		if (!open) return;
		for (const child of node.children) {
			if (this.matches(child)) this.drawNode(el, child, depth + 1);
		}
	}

	private drawRow(el: HTMLElement, node: Node, depth: number, hint: string | null) {
		const { path } = node;
		const parent = path === "" ? null : parentOf(path);
		const own = this.draft[path] !== undefined;
		const on = isOn(this.draft, path);
		const row = el.createDiv({ cls: "rmobsidian-row" });
		row.setCssProps({ "--rmobsidian-depth": String(depth) });
		row.toggleClass("is-on", on);
		row.toggleClass("is-following", !own && parent !== null);

		const arrow = row.createEl("button", { cls: "rmobsidian-arrow clickable-icon" });
		if (node.children.length > 0) {
			const open = this.filter !== "" || this.expanded.has(path);
			setIcon(arrow, open ? "chevron-down" : "chevron-right");
			arrow.setAttribute("aria-label", open ? `Close ${node.name}` : `Open ${node.name}`);
			arrow.addEventListener("click", () => {
				if (this.expanded.has(path)) this.expanded.delete(path);
				else this.expanded.add(path);
				this.drawTree();
			});
		} else {
			arrow.disabled = true;
			arrow.addClass("is-leaf");
			arrow.setAttribute("aria-hidden", "true");
		}

		const label = row.createEl("label", { cls: "rmobsidian-label" });
		const box = label.createEl("input", { type: "checkbox" });
		box.checked = on;
		box.addEventListener("change", () => {
			this.draft[path] = box.checked;
			this.drawTree();
			this.drawCount();
		});
		setIcon(label.createSpan({ cls: "rmobsidian-folder-icon" }), path === "" ? "home" : "folder");
		label.createSpan({ cls: "rmobsidian-name", text: node.name });

		const inside = node.children.length > 0 ? this.countInside(node) : null;
		const notes: string[] = [];
		if (hint) notes.push(hint);
		if (!own && parent !== null) notes.push(`follows ${parent.split("/").pop() ?? parent}`);
		if (inside && !(this.filter !== "" || this.expanded.has(path))) notes.push(`${inside.on} of ${inside.total} inside on`);
		if (notes.length > 0) row.createSpan({ cls: "rmobsidian-note", text: notes.join(" · ") });

		if (own && parent !== null) {
			const reset = row.createEl("button", { cls: "rmobsidian-reset clickable-icon" });
			setIcon(reset, "rotate-ccw");
			reset.setAttribute("aria-label", `Let ${node.name} follow its parent folder again`);
			reset.addEventListener("click", () => {
				delete this.draft[path];
				this.drawTree();
				this.drawCount();
			});
		}
	}

	private countInside(node: Node): { on: number; total: number } {
		let on = 0;
		let total = 0;
		const walk = (at: Node) => {
			for (const child of at.children) {
				total += 1;
				if (isOn(this.draft, child.path)) on += 1;
				walk(child);
			}
		};
		walk(node);
		return { on, total };
	}
}
