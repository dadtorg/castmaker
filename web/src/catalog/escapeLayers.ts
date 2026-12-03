import { useEffect } from 'react';
let stack: symbol[] = [];
export function useEscapeLayer(active: boolean, onEscape: () => void): void {
    useEffect(() => {
        if (!active)
            return;
        const id = Symbol('escape-layer');
        stack.push(id);
        const onKey = (event: KeyboardEvent) => {
            if (event.key !== 'Escape')
                return;
            const target = event.target;
            if (target instanceof HTMLElement
                && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName))
                return;
            if (stack[stack.length - 1] !== id)
                return;
            onEscape();
        };
        window.addEventListener('keydown', onKey);
        return () => {
            window.removeEventListener('keydown', onKey);
            stack = stack.filter((x) => x !== id);
        };
    }, [active, onEscape]);
}
