export async function copyText(text: string): Promise<void> {
    if (window.isSecureContext && navigator.clipboard?.writeText) {
        try {
            await navigator.clipboard.writeText(text);
            return;
        }
        catch {
        }
    }
    const area = document.createElement('textarea');
    area.value = text;
    area.setAttribute('readonly', '');
    area.style.position = 'fixed';
    area.style.top = '0';
    area.style.left = '0';
    area.style.opacity = '0';
    document.body.appendChild(area);
    const previous = document.activeElement as HTMLElement | null;
    area.select();
    let ok = false;
    try {
        ok = document.execCommand('copy');
    }
    finally {
        document.body.removeChild(area);
        previous?.focus?.();
    }
    if (!ok)
        throw new Error('copy unavailable');
}
