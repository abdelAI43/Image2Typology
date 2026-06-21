import { Suspense, Component, type ReactNode, useMemo } from 'react';
import { Canvas } from '@react-three/fiber';
import { OrbitControls, Bounds, useGLTF } from '@react-three/drei';
import { Box } from 'lucide-react';
import * as THREE from 'three';

/** Loads a GLB/GLTF from a URL. Keyed by url upstream so it remounts on change. */
function Model({ url, edges = false }: { url: string; edges?: boolean }) {
  const { scene } = useGLTF(url);

  // Clone the cached scene so THIS viewer owns its own object3D. The Floor Editor
  // loads the same GLB; without a clone, opening it re-parents the shared scene out
  // of here (and disposing it on close empties this viewer). dispose={null} keeps the
  // shared geometry/materials alive across both. Metalness fix applied to the clone
  // (trimesh GLBs export metallic PBR mats that render black with no env map).
  const model = useMemo(() => {
    const clone = scene.clone(true);
    const meshesToOutline: THREE.Mesh[] = [];
    clone.traverse((obj) => {
      if (!(obj instanceof THREE.Mesh)) return;
      if (obj.geometry && !obj.geometry.attributes.normal) {
        obj.geometry.computeVertexNormals();
      }
      const fixMaterial = (mat: THREE.Material) => {
        if (mat instanceof THREE.MeshStandardMaterial || mat instanceof THREE.MeshPhysicalMaterial) {
          mat.metalness = 0;
          mat.roughness = Math.max(mat.roughness, 0.6);
          if (!mat.map) {
            const c = mat.color;
            const lum = 0.2126 * c.r + 0.7152 * c.g + 0.0722 * c.b;
            if (lum < 0.05) mat.color.set(new THREE.Color('#b8bec9'));
          }
          mat.needsUpdate = true;
        }
      };
      if (Array.isArray(obj.material)) obj.material.forEach(fixMaterial);
      else if (obj.material) fixMaterial(obj.material);
      if (edges) meshesToOutline.push(obj);
    });
    // Add crisp boundary lines for each room mesh when edges mode is on
    if (edges) {
      meshesToOutline.forEach((mesh) => {
        const lines = new THREE.LineSegments(
          new THREE.EdgesGeometry(mesh.geometry, 25),
          new THREE.LineBasicMaterial({ color: '#0d1117', transparent: true, opacity: 0.9 }),
        );
        mesh.add(lines);
      });
    }
    return clone;
  }, [scene, edges]);

  return <primitive object={model} dispose={null} />;
}

/** Catches loader failures (bad/missing GLB) so the viewer degrades gracefully. */
class GLBErrorBoundary extends Component<{ children: ReactNode; onError: () => void }, { failed: boolean }> {
  constructor(props: { children: ReactNode; onError: () => void }) {
    super(props);
    this.state = { failed: false };
  }
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch() {
    this.props.onError();
  }
  render() {
    if (this.state.failed) return null;
    return this.props.children;
  }
}

function Placeholder({ label }: { label: string }) {
  return (
    <div
      style={{
        height: '100%',
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        gap: 10,
        color: 'var(--text-muted)',
      }}
    >
      <Box size={28} strokeWidth={1.2} />
      <span style={{ fontFamily: 'var(--font-mono)', fontSize: 11, letterSpacing: '0.06em' }}>
        {label}
      </span>
    </div>
  );
}

interface Props {
  /** Absolute URL to a .glb/.gltf, or null when nothing has been built yet. */
  url: string | null;
  /** When true, draw crisp EdgeGeometry outlines on every mesh (use for 3D Layout). */
  edges?: boolean;
}

export default function Stage3D({ url, edges = false }: Props) {
  if (!url) return <Placeholder label="3D model appears here" />;

  return (
    <Canvas
      key={url}
      camera={{ position: [7, 6, 7], fov: 45 }}
      dpr={[1, 2]}
      style={{ width: '100%', height: '100%' }}
    >
      <color attach="background" args={['#0d1117']} />
      <hemisphereLight args={['#cfe0ff', '#0d1117', 0.7]} />
      <ambientLight intensity={0.45} />
      <directionalLight position={[6, 12, 6]} intensity={1.1} castShadow />
      <directionalLight position={[-6, 4, -3]} intensity={0.35} />
      <gridHelper args={[40, 40, '#2a3550', '#161d2b']} position={[0, -0.01, 0]} />
      <GLBErrorBoundary onError={() => {}}>
        <Suspense fallback={null}>
          <Bounds fit clip observe margin={1.25}>
            <Model url={url} edges={edges} />
          </Bounds>
        </Suspense>
      </GLBErrorBoundary>
      <OrbitControls makeDefault enableDamping dampingFactor={0.08} />
    </Canvas>
  );
}
