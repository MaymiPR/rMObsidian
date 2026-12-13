import { ShownNumber, remarkableNumbers } from "./model";

/**
 * List numbers as the reMarkable counts them, for the reading view.
 *
 * The reading view draws a note one block at a time (a paragraph, a whole list) and lets
 * the browser number each list. Here the items of a drawn block are matched, in order,
 * with the numbered lines the block was made from, and each item is given the reMarkable's
 * number as its own (`value`). The note itself is not touched.
 */

let counted: { text: string; numbers: (ShownNumber | null)[] } | null = null;

/** The reMarkable's numbers for the numbered lines `first` to `last` (counted from 0) of a note. */
export function numbersFor(text: string, first: number, last: number): number[] {
	// Counted over the whole note: a block is drawn alone, but the count may start above it.
	if (!counted || counted.text !== text) counted = { text, numbers: remarkableNumbers(text.split("\n")) };
	const out: number[] = [];
	for (let n = first; n <= last; n++) {
		const number = counted.numbers[n];
		if (number) out.push(number.remarkable);
	}
	return out;
}

/**
 * Give the numbered items of a drawn block these numbers. Returns false, and changes
 * nothing, when the block does not have exactly one numbered item per number: then
 * something in it is not a plain list (a quote, code inside an item), and it is left as it is.
 */
export function renumber(block: HTMLElement, numbers: number[]): boolean {
	const items = Array.from(block.querySelectorAll<HTMLLIElement>("ol > li"));
	if (items.length === 0 || items.length !== numbers.length) return false;
	items.forEach((item, i) => {
		item.value = numbers[i] ?? 1;
	});
	// 1. at the first level, a. at the second, i. at the third, as the reMarkable writes them
	const styles = ["decimal", "lower-alpha", "lower-roman"];
	for (const list of Array.from(block.querySelectorAll<HTMLOListElement>("ol"))) {
		let level = 0;
		for (let up = list.parentElement; up && up !== block; up = up.parentElement) if (up.tagName === "LI") level++;
		list.style.listStyleType = styles[Math.min(level, 2)] ?? "decimal";
	}
	return true;
}
