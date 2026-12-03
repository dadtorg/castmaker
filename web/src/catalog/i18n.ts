import EN from './locales.en.json';
const FALLBACK = EN as Record<string, string>;
let TABLE: Record<string, string> = {};
let LOCALE = 'en';
export function setStrings(strings: Record<string, string>, locale: string) {
    TABLE = strings;
    LOCALE = locale;
}
export function locale() {
    return LOCALE;
}
function plural(body: string, count: number): string {
    const forms: Record<string, string> = {};
    let i = 0;
    while (i < body.length) {
        const match = /^\s*(=\d+|zero|one|two|few|many|other)\s*\{/.exec(body.slice(i));
        if (!match)
            break;
        const name = match[1];
        let depth = 1;
        let j = i + match[0].length;
        const start = j;
        while (j < body.length && depth > 0) {
            if (body[j] === '{')
                depth++;
            else if (body[j] === '}')
                depth--;
            if (depth > 0)
                j++;
        }
        forms[name!] = body.slice(start, j);
        i = j + 1;
    }
    const exact = forms[`=${count}`];
    if (exact !== undefined)
        return exact.replace(/#/g, String(count));
    let category = 'other';
    try {
        category = new Intl.PluralRules(LOCALE).select(count);
    }
    catch {
    }
    const chosen = forms[category] ?? forms.other ?? '';
    return chosen.replace(/#/g, String(count));
}
export function t(key: string, vars?: Record<string, string | number>): string {
    const raw = TABLE[key] ?? FALLBACK[key];
    if (raw === undefined)
        return key;
    let out = '';
    let i = 0;
    while (i < raw.length) {
        const open = raw.indexOf('{', i);
        if (open === -1) {
            out += raw.slice(i);
            break;
        }
        out += raw.slice(i, open);
        let depth = 1;
        let j = open + 1;
        while (j < raw.length && depth > 0) {
            if (raw[j] === '{')
                depth++;
            else if (raw[j] === '}')
                depth--;
            if (depth > 0)
                j++;
        }
        if (depth > 0) {
            out += raw.slice(open);
            break;
        }
        const inner = raw.slice(open + 1, j);
        const comma = inner.indexOf(',');
        const name = (comma === -1 ? inner : inner.slice(0, comma)).trim();
        const rest = comma === -1 ? '' : inner.slice(comma + 1).trim();
        if (rest.startsWith('plural')) {
            const body = rest.slice('plural'.length).replace(/^\s*,/, '');
            out += plural(body, Number(vars?.[name] ?? 0));
        }
        else {
            const value = vars?.[name];
            out += value === undefined ? `{${inner}}` : String(value);
        }
        i = j + 1;
    }
    return out;
}
