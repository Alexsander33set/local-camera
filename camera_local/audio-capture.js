/* Mono PCM only; no recording, network access or audible local output. */
class CameraCapture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.buffer = new ArrayBuffer(2240);
    this.view = new DataView(this.buffer);
    this.offset = 0;
  }
  process(inputs) {
    const channel = inputs[0]?.[0];
    if (!channel) return true;
    for (const sample of channel) {
      this.view.setInt16(this.offset * 2, Math.round(Math.max(-1, Math.min(1, sample)) * 32767), true);
      if (++this.offset === 1120) {
        this.port.postMessage(this.buffer, [this.buffer]);
        this.buffer = new ArrayBuffer(2240);
        this.view = new DataView(this.buffer);
        this.offset = 0;
      }
    }
    return true;
  }
}
registerProcessor('camera-capture', CameraCapture);
