import { describe, expect, it } from 'vitest';
import {
    CEDAR_WORLD_ID,
    extractWorldFaces,
    gridToUv,
    RU,
    SX,
    SY,
    SZ,
    type VoxelWorld,
    type WorldFaces,
} from './voxel-world';
import { buildCedarSanctuary, getCedarWorldAndFaces } from './worlds';

const columnKey = (x: number, y: number) => `${x},${y}`;

/** Buckets cloud voxels by their `(x, y)` column, preserving cell order. */
function indexCloudColumns(cells: Array<[number, number, number]>) {
    const columns = new Map<string, Array<[number, number, number]>>();
    for (const cell of cells) {
        const key = columnKey(cell[0], cell[1]);
        const list = columns.get(key);
        if (list) list.push(cell);
        else columns.set(key, [cell]);
    }
    return columns;
}

/** Queues the four orthogonal neighbours of a column that are still unvisited. */
function pushUnseenNeighbors(
    key: string,
    columns: Map<string, Array<[number, number, number]>>,
    seen: Set<string>,
    stack: string[],
) {
    const [cx, cy] = key.split(',').map(Number);
    for (const [dx, dy] of [
        [1, 0],
        [-1, 0],
        [0, 1],
        [0, -1],
    ]) {
        const neighbor = columnKey(cx + dx, cy + dy);
        if (!columns.has(neighbor) || seen.has(neighbor)) continue;
        seen.add(neighbor);
        stack.push(neighbor);
    }
}

/** Floods one orthogonally connected cloud cluster from its first unvisited column. */
function floodColumnCluster(
    startKey: string,
    columns: Map<string, Array<[number, number, number]>>,
    seen: Set<string>,
) {
    const stack = [startKey];
    const cluster: Array<[number, number, number]> = [];
    while (stack.length > 0) {
        const cur = stack.pop() as string;
        cluster.push(...(columns.get(cur) ?? []));
        pushUnseenNeighbors(cur, columns, seen, stack);
    }
    return cluster;
}

/** Splits a world's cloud voxels into per-cloud clusters, collapsing z into columns first. */
function groupCloudClusters(cells: Array<[number, number, number]>) {
    const columns = indexCloudColumns(cells);
    const seen = new Set<string>();
    const clusters: Array<Array<[number, number, number]>> = [];
    for (const key of columns.keys()) {
        if (seen.has(key)) continue;
        seen.add(key);
        clusters.push(floodColumnCluster(key, columns, seen));
    }
    return clusters;
}

/** Whether a grid position lies inside the 144×144×64 voxel volume. */
function inVoxelGrid(x: number, y: number, z: number): boolean {
    return x >= 0 && x < SX && y >= 0 && y < SY && z >= 0 && z < SZ;
}

/** Terrain membership for an in-bounds position; anything outside the volume is empty. */
function terrainKeyAt(x: number, y: number, z: number, terrainKeys: Set<number>): boolean {
    if (!inVoxelGrid(x, y, z)) return false;
    return terrainKeys.has((z * SY + y) * SX + x);
}

/** Sweeps the 7³ shell around one voxel for any non-cloud geometry. */
function shellHitsTerrain(cx: number, cy: number, cz: number, terrainKeys: Set<number>): boolean {
    for (let dz = -3; dz <= 3; dz++) {
        for (let dy = -3; dy <= 3; dy++) {
            for (let dx = -3; dx <= 3; dx++) {
                if (terrainKeyAt(cx + dx, cy + dy, cz + dz, terrainKeys)) return true;
            }
        }
    }
    return false;
}

/** True when any voxel of the cluster sits within the 3-voxel shell around non-cloud geometry. */
function touchesTerrainWithin3(
    cluster: Array<[number, number, number]>,
    terrainKeys: Set<number>,
): boolean {
    for (const [cx, cy, cz] of cluster) {
        if (shellHitsTerrain(cx, cy, cz, terrainKeys)) return true;
    }
    return false;
}

/** True when the voxel at `(x, y, z)` is solid and belongs to a cloud material. */
function cloudVoxelAt(
    world: VoxelWorld,
    cloudSet: Set<number>,
    x: number,
    y: number,
    z: number,
): boolean {
    const idx = (z * SY + y) * SX + x;
    if (!world.solid[idx]) return false;
    return cloudSet.has(world.material[idx]);
}

/** Records the lowest cloud course of every `(x, y)` column on one z plane. */
function scanCloudColumnsForZ(
    world: VoxelWorld,
    cloudSet: Set<number>,
    z: number,
    colMinZ: Map<string, number>,
): void {
    for (let y = 0; y < SY; y++) {
        for (let x = 0; x < SX; x++) {
            if (!cloudVoxelAt(world, cloudSet, x, y, z)) continue;
            const key = columnKey(x, y);
            if (!colMinZ.has(key)) colMinZ.set(key, z);
        }
    }
}

/** Lowest cloud z per `(x, y)` column across the whole volume. */
function cloudColumnMinZ(world: VoxelWorld, cloudSet: Set<number>) {
    const colMinZ = new Map<string, number>();
    for (let z = 0; z < SZ; z++) scanCloudColumnsForZ(world, cloudSet, z, colMinZ);
    return colMinZ;
}

/** Counts +x/+y neighbour column pairs that share a flat cloud underside. */
function countNeighborBasePairs(colMinZ: Map<string, number>) {
    let sameBasePairs = 0;
    let totalNeighborPairs = 0;
    for (const [key, minZ] of colMinZ) {
        const [xs, ys] = key.split(',');
        const x = Number(xs);
        const y = Number(ys);
        for (const [dx, dy] of [
            [1, 0],
            [0, 1],
        ]) {
            const nMinZ = colMinZ.get(columnKey(x + dx, y + dy));
            if (nMinZ === undefined) continue;
            totalNeighborPairs++;
            if (nMinZ === minZ) sameBasePairs++;
        }
    }
    return { sameBasePairs, totalNeighborPairs };
}

/** Every face layer must be sorted back-to-front by its painter key. */
function assertPainterOrderMonotonic(faces: WorldFaces): void {
    for (const layer of [faces.cloudsFar, faces.cloudsNear, faces.island]) {
        for (let i = 1; i < layer.length; i++) {
            expect(layer[i][0]).toBeGreaterThanOrEqual(layer[i - 1][0]);
        }
    }
}

/** Splits solid voxels on one z plane into cloud cells and terrain indices. */
function classifyCloudPlane(
    world: VoxelWorld,
    cloudSet: Set<number>,
    z: number,
    cells: Array<[number, number, number]>,
    terrainKeys: Set<number>,
): void {
    for (let y = 0; y < SY; y++) {
        for (let x = 0; x < SX; x++) {
            const idx = (z * SY + y) * SX + x;
            if (!world.solid[idx]) continue;
            if (cloudSet.has(world.material[idx])) cells.push([x, y, z]);
            else terrainKeys.add(idx);
        }
    }
}

/** Collects every cloud voxel plus the index set of all non-cloud solid voxels. */
function collectCloudCells(world: VoxelWorld) {
    const cloudSet = new Set(world.cloudMaterials);
    const terrainKeys = new Set<number>();
    const cells: Array<[number, number, number]> = [];
    for (let z = 0; z < SZ; z++) classifyCloudPlane(world, cloudSet, z, cells, terrainKeys);
    return { cells, terrainKeys };
}

/** Asserts one cluster is a flat-bottomed, sharply inset stepped dome clear of terrain. */
function assertSteppedDomeCluster(
    cluster: Array<[number, number, number]>,
    terrainKeys: Set<number>,
): void {
    const baseZ = Math.min(...cluster.map((c) => c[2]));
    const topZ = Math.max(...cluster.map((c) => c[2]));
    const baseCells = cluster.filter((c) => c[2] === baseZ);
    const topCells = cluster.filter((c) => c[2] === topZ);
    const xs = topCells.map((c) => c[0]);
    const ys = topCells.map((c) => c[1]);
    const bboxArea =
        (Math.max(...xs) - Math.min(...xs) + 1) * (Math.max(...ys) - Math.min(...ys) + 1);

    // A stepped dome: the crown must inset sharply instead of repeating the slab footprint.
    expect(topZ - baseZ).toBeGreaterThanOrEqual(2);
    expect(topCells.length / baseCells.length).toBeLessThanOrEqual(0.75);
    // A rectangular crown fills its bounding box; a rounded puff does not.
    expect(topCells.length / bboxArea).toBeLessThanOrEqual(0.92);
    // Clouds float clear of the lodge roofline and the canopy.
    expect(baseZ).toBeGreaterThanOrEqual(24);

    expect(touchesTerrainWithin3(cluster, terrainKeys)).toBe(false);
}

/** Tallies solid near-plane cloud voxels by their palette tone. */
function tallyCloudTones(world: VoxelWorld, nearSet: Set<number>) {
    const toneCounts = new Map<string, number>();
    let nearTotal = 0;
    for (let z = 0; z < SZ; z++) {
        for (let y = 0; y < SY; y++) {
            for (let x = 0; x < SX; x++) {
                const idx = (z * SY + y) * SX + x;
                if (!world.solid[idx] || !nearSet.has(world.material[idx])) continue;
                const color = world.palette[world.material[idx] - 1].color;
                const tone = `${color.r},${color.g},${color.b}`;
                toneCounts.set(tone, (toneCounts.get(tone) ?? 0) + 1);
                nearTotal++;
            }
        }
    }
    return { toneCounts, nearTotal };
}

/** Orders the observed tones from darkest to brightest by perceived luminance. */
function rankTonesByLuminance(toneCounts: Map<string, number>) {
    return [...toneCounts.entries()]
        .map(([tone, count]) => {
            const [r, g, b] = tone.split(',').map(Number);
            return { count, luminance: 0.2126 * r + 0.7152 * g + 0.0722 * b };
        })
        .sort((a, b) => a.luminance - b.luminance);
}

describe('worlds (panoramic Cedar Sanctuary diorama & cached face extraction)', () => {
    it('builds the wide panoramic Cedar Sanctuary deterministically with cached face extraction', () => {
        const first = getCedarWorldAndFaces();
        const second = getCedarWorldAndFaces();
        expect(first).toBe(second);

        expect(first.world.worldId).toBe(CEDAR_WORLD_ID);
        expect(first.world.voxelCount).toBeGreaterThan(8000);
        expect(first.world.lamps.length).toBeGreaterThanOrEqual(8);
        expect(first.world.petals.length).toBe(24);
        expect(first.world.fireflies.length).toBe(18);
        expect(first.world.koi.length).toBe(2);
        expect(first.faces.island.length).toBeGreaterThan(3000);
        expect(first.faces.cloudsFar.length).toBeGreaterThan(100);
        expect(first.faces.cloudsNear.length).toBeGreaterThan(100);

        // Verify wide horizontal span along camera u-axis (> 140 diagonal voxel units)
        let minU = Number.POSITIVE_INFINITY;
        let maxU = Number.NEGATIVE_INFINITY;
        for (const [, x, y] of first.faces.island) {
            const [u] = gridToUv(x, y);
            if (u < minU) minU = u;
            if (u > maxU) maxU = u;
        }
        expect(maxU - minU).toBeGreaterThanOrEqual(RU * 1.8);
    });

    it('shapes 3D voxel clouds as flat-bottomed slabs with monotonic painter sort order', () => {
        const a = buildCedarSanctuary(20261125);
        const b = buildCedarSanctuary(20261125);
        expect(a.voxelCount).toBe(b.voxelCount);
        expect(a.lamps).toEqual(b.lamps);

        const cloudSet = new Set(a.cloudMaterials);
        const colMinZ = cloudColumnMinZ(a, cloudSet);
        const { sameBasePairs, totalNeighborPairs } = countNeighborBasePairs(colMinZ);
        expect(totalNeighborPairs).toBeGreaterThan(50);
        expect(sameBasePairs / totalNeighborPairs).toBeGreaterThanOrEqual(0.99);

        assertPainterOrderMonotonic(extractWorldFaces(a));
    });

    it('sculpts puffy stepped cloud silhouettes instead of plain rectangular slabs', () => {
        const w = buildCedarSanctuary(20261125);
        const { cells, terrainKeys } = collectCloudCells(w);
        expect(cells.length).toBeGreaterThan(300);

        const clusters = groupCloudClusters(cells);
        expect(clusters.length).toBeGreaterThanOrEqual(5);

        for (const cluster of clusters) {
            assertSteppedDomeCluster(cluster, terrainKeys);
        }
    });

    it('keeps the cloud volume on the under→mid→top ramp instead of flooding it with the top tone', () => {
        const w = buildCedarSanctuary(20261125);
        const farSet = new Set(w.farCloudMaterials);
        // buildStandardClouds registers [under, mid, top] per plane, near plane first.
        const nearMats = w.cloudMaterials.filter((id) => !farSet.has(id));

        const nearSet = new Set(nearMats);
        const { toneCounts, nearTotal } = tallyCloudTones(w, nearSet);

        // Each cloud registers its own three materials, so rank the distinct tones by luminance.
        const tones = rankTonesByLuminance(toneCounts);
        expect(tones).toHaveLength(3);

        const share = (index: number) => tones[index].count / nearTotal;
        expect(nearTotal).toBeGreaterThan(500);
        // A one-course crown can never own more than a third of the body volume.
        expect(share(2)).toBeLessThanOrEqual(0.3);
        // The mid tone must dominate, and the underside must stay a minority band.
        expect(share(1)).toBeGreaterThanOrEqual(0.45);
        expect(share(0)).toBeLessThanOrEqual(0.35);
    });
});
