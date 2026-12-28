export default function create({THREE,renderer,width,height}) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x10192b);
  const camera = new THREE.PerspectiveCamera(42,width/height,.1,50);
  camera.position.z = 5;
  const shape = new THREE.Mesh(new THREE.TorusGeometry(.96,.24,18,48),
    new THREE.MeshNormalMaterial());
  scene.add(shape);
  return (frame, seconds) => {
    shape.rotation.set(.5, seconds*5, .3);
    shape.position.x = Math.sin(seconds*4)-.5;
    renderer.render(scene,camera);
  };
}
