import { PMREMGenerator, type Texture, type WebGLRenderer } from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

const made = new WeakMap<WebGLRenderer, Texture>();

/**
 * 금속이 비출 주변(three.js 의 절차적 방 환경, 파일 · 인터넷 없이 만든다).
 * 금속은 주변을 비춰야 색이 보이는데 빈 장면에서는 검게 보여서, 카이랄 구조의 금속 부분에만 쓴다(데이터 색에는 쓰지 않음).
 */
export function metalEnvironment(renderer: WebGLRenderer): Texture {
  const found = made.get(renderer);
  if (found) return found;
  const pmrem = new PMREMGenerator(renderer);
  const room = new RoomEnvironment();
  const texture = pmrem.fromScene(room, 0.04).texture;
  room.dispose();
  pmrem.dispose();
  made.set(renderer, texture);
  return texture;
}
