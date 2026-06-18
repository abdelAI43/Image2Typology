import { Suspense, Component, type ReactNode } from 'react';
import { Canvas } from '@react-three/fiber';
import { OrbitControls, Bounds, useGLTF } from '@react-three/drei';
import { Box } from 'lucide-react';

/** Loads a GLB/GLTF from a URL. Keyed by url upstream so it remounts on change. */
function Model({ url }: { url: string }) {
  const { scene } = useGLTF(url);
  return <primitive object={scene} />;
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
}

export default function Stage3D({ url }: Props) {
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
            <Model url={url} />
          </Bounds>
        </Suspense>
      </GLBErrorBoundary>
      <OrbitControls makeDefault enableDamping dampingFactor={0.08} />
    </Canvas>
  );
}
