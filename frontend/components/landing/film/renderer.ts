import { clamp, type Frame } from "./camera";
import { FRAGMENT, VERTEX } from "./shaders";

export interface Renderer {
  upload(shot: number, picture: TexImageSource): void;
  resize(width: number, height: number): void;
  draw(shot: number, frame: Frame, extras: { blur: [number, number]; time: number; crops: [number, number][] }): void;
  dispose(): void;
}

/** Null when the browser has no real graphics chip to draw with: the page then shows still photographs. */
export function createRenderer(canvas: HTMLCanvasElement, shots: number): Renderer | null {
  const gl = canvas.getContext("webgl2", { alpha: false, antialias: false, depth: false, powerPreference: "high-performance", failIfMajorPerformanceCaveat: true });
  if (!gl || gl.isContextLost()) return null;
  // Chrome does not always admit that the processor is standing in for a missing graphics chip.
  const info = gl.getExtension("WEBGL_debug_renderer_info");
  if (/swiftshader|llvmpipe|software|basic render/i.test(String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER)))) return null;

  const program = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]] as const) {
    const shader = gl.createShader(type)!;
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
    gl.deleteShader(shader);
  }
  gl.bindAttribLocation(program, 0, "corner");
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    console.error("Landing film shader:", gl.getProgramInfoLog(program));
    return null;
  }
  gl.useProgram(program);

  const triangle = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, triangle);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 2, 0, 0, 2]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);

  const locations = new Map<string, WebGLUniformLocation | null>();
  const at = (name: string) => {
    if (!locations.has(name)) locations.set(name, gl.getUniformLocation(program, name));
    return locations.get(name)!;
  };
  const set = (name: string, value: number | readonly number[]) => {
    if (typeof value === "number") gl.uniform1f(at(name), value);
    else if (value.length === 2) gl.uniform2fv(at(name), value);
    else gl.uniform4fv(at(name), value);
  };
  gl.uniform1i(at("B"), 1);

  const textures = Array.from({ length: shots }, () => {
    const texture = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, texture);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, 1, 1, 0, gl.RGB, gl.UNSIGNED_BYTE, new Uint8Array([70, 58, 58]));
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
    return texture;
  });
  const mipmapped = new Set<number>(); // shots whose mipmaps match their newest frame
  const bind = (unit: number, shot: number, mipmaps = false) => {
    gl.activeTexture(gl.TEXTURE0 + unit);
    gl.bindTexture(gl.TEXTURE_2D, textures[shot]);
    if (mipmaps && !mipmapped.has(shot)) {
      gl.generateMipmap(gl.TEXTURE_2D);
      mipmapped.add(shot);
    }
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, mipmaps ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR);
  };

  return {
    upload(shot, picture) {
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, textures[shot]);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGB, gl.RGB, gl.UNSIGNED_BYTE, picture);
      mipmapped.delete(shot);
    },
    resize(width, height) {
      if (canvas.width === width && canvas.height === height) return;
      canvas.width = width;
      canvas.height = height;
      gl.viewport(0, 0, width, height);
    },
    draw(shot, f, { blur, time, crops }) {
      const values = {
        viewA: f.viewA, viewB: f.viewB, spot: f.spot, eye: f.eye, cropA: crops[shot], cropB: crops[shot + 1],
        resolution: [canvas.width, canvas.height], mode: f.mode, mixv: f.mix, exposure: f.exposure, saturation: f.saturation,
        grow: f.grow, hot: f.hot, rim: f.rim, dark: f.dark, gainA: f.gainA, gainB: f.gainB, blurA: blur[0], blurB: blur[1], time,
        samples: clamp(Math.ceil(Math.max(...blur) * 45), 4, 10), // slow moves need fewer to look smooth
      };
      for (const [name, value] of Object.entries(values)) set(name, value);
      if (f.corners) gl.uniform2fv(at("corners"), f.corners.flat());
      // The light spilling around a door is the next shot at its blurriest, which needs mipmaps.
      bind(1, shot + 1, f.corners !== null && f.mix > 0 && f.rim > 0);
      bind(0, shot);
      gl.drawArrays(gl.TRIANGLES, 0, 3);
    },
    dispose() {
      textures.forEach((t) => gl.deleteTexture(t));
      gl.deleteBuffer(triangle);
      gl.deleteProgram(program);
    },
  };
}
