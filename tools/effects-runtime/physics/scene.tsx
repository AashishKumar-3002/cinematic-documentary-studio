import React, {Suspense, useEffect, useRef} from 'react';
import {createRoot} from 'react-dom/client';
import {Canvas, useThree} from '@react-three/fiber';
import {Physics, RigidBody, useRapier, type RapierRigidBody} from '@react-three/rapier';

declare global {
  interface Window {
    physicsReady: boolean;
    advancePhysics: (frames: number) => {x: number; y: number; z: number};
  }
}

function Probe({body}: {body: React.RefObject<RapierRigidBody | null>}) {
  const {step} = useRapier();
  const {advance} = useThree();
  useEffect(() => {
    if (!body.current) return;
    let frame = 0;
    window.advancePhysics = (frames) => {
      if (!Number.isInteger(frames) || frames < 0 || frames > 3600) throw new Error('Invalid step count');
      for (let i = 0; i < frames; i++) step(1 / 60);
      frame += frames;
      advance(frame / 60, true);
      const p = body.current!.translation();
      document.getElementById('result')!.textContent = `60 Hz physics · ${frame} steps · height ${p.y.toFixed(3)}`;
      return {x: p.x, y: p.y, z: p.z};
    };
    window.advancePhysics(0);
    window.physicsReady = true;
    return () => { window.physicsReady = false; };
  }, [advance, body, step]);
  return null;
}

function World() {
  const body = useRef<RapierRigidBody>(null);
  return <>
    <ambientLight intensity={0.9}/>
    <directionalLight position={[5, 8, 4]} intensity={2}/>
    <Physics paused timeStep={1 / 60} interpolate={false} gravity={[0, -9.81, 0]}>
      <RigidBody ref={body} position={[0, 4, 0]} colliders="cuboid" restitution={0.15}>
        <mesh><boxGeometry args={[1, 1, 1]}/><meshStandardMaterial color="#eab44f"/></mesh>
      </RigidBody>
      <RigidBody type="fixed" position={[0, -0.5, 0]} colliders="cuboid">
        <mesh><boxGeometry args={[10, 1, 10]}/><meshStandardMaterial color="#314858"/></mesh>
      </RigidBody>
      <Probe body={body}/>
    </Physics>
  </>;
}

createRoot(document.getElementById('root')!).render(
  <Canvas frameloop="never" camera={{position: [7, 5, 8], fov: 45}} gl={{preserveDrawingBuffer: true}}>
    <color attach="background" args={['#101b26']}/>
    <Suspense fallback={null}><World/></Suspense>
  </Canvas>
);
