import type { Job, Scene } from './types';
export function affectedSceneIds(jobs: Job[], previousPrint: string, scenes: Scene[]): string[] | null {
    const before = new Map<string, string>();
    for (const entry of previousPrint.split('|')) {
        const at = entry.lastIndexOf(':');
        if (at > 0)
            before.set(entry.slice(0, at), entry.slice(at + 1));
    }
    const sceneOfImage = new Map<string, string>();
    const known = new Set<string>();
    for (const scene of scenes) {
        known.add(scene.id);
        for (const image of scene.images)
            sceneOfImage.set(image.id, scene.id);
    }
    const touched = new Set<string>();
    const present = new Set<string>();
    for (const job of jobs) {
        present.add(job.id);
        if (before.get(job.id) === job.state)
            continue;
        if (job.target_type === 'image') {
            const sceneId = job.scene_id ?? sceneOfImage.get(job.target_id);
            if (!sceneId)
                return null;
            touched.add(sceneId);
        }
        else if (job.target_type === 'scene') {
            touched.add(job.scene_id ?? job.target_id);
        }
        else {
            return null;
        }
    }
    for (const [id, state] of before) {
        if (present.has(id))
            continue;
        if (state !== 'done' && state !== 'error')
            return null;
    }
    return [...touched];
}
