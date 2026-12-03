export type DiffOp = {
    text: string;
    state: 'same' | 'add' | 'del';
};
function tokens(text: string): string[] {
    return text.match(/\s*\S+/g) ?? [];
}
export function diffWords(before: string, after: string): DiffOp[] {
    const a = tokens(before);
    const b = tokens(after);
    if (a.length * b.length > 4000000) {
        return [
            ...(before ? [{ text: before, state: 'del' as const }] : []),
            ...(after ? [{ text: after, state: 'add' as const }] : []),
        ];
    }
    const table: number[][] = Array.from({ length: a.length + 1 }, () => Array.from({ length: b.length + 1 }, () => 0));
    for (let i = a.length - 1; i >= 0; i--) {
        for (let j = b.length - 1; j >= 0; j--) {
            table[i]![j]! = a[i]!.trim() === b[j]!.trim()
                ? table[i + 1]![j + 1]! + 1
                : Math.max(table[i + 1]![j]!, table[i]![j + 1]!);
        }
    }
    const ops: DiffOp[] = [];
    const push = (text: string, state: DiffOp['state']) => {
        const last = ops[ops.length - 1];
        if (last && last.state === state)
            last.text += text;
        else
            ops.push({ text, state });
    };
    let i = 0;
    let j = 0;
    while (i < a.length && j < b.length) {
        if (a[i]!.trim() === b[j]!.trim()) {
            push(a[i]!, 'same');
            i++;
            j++;
        }
        else if (table[i + 1]![j]! >= table[i]![j + 1]!) {
            push(a[i]!, 'del');
            i++;
        }
        else {
            push(b[j]!, 'add');
            j++;
        }
    }
    while (i < a.length)
        push(a[i++]!, 'del');
    while (j < b.length)
        push(b[j++]!, 'add');
    return ops;
}
export function changed(ops: DiffOp[]): number {
    return ops
        .filter((op) => op.state !== 'same')
        .reduce((n, op) => n + (op.text.match(/\S+/g) ?? []).length, 0);
}
