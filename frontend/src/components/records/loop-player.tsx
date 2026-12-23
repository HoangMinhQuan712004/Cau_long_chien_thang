"use client";

import { useEffect, useRef } from "react";
import { type RecordVideo, videoYoutubeId, youtubeEmbed } from "@/lib/video";

// Trình phát không người bấm (màn hình TV): tắt tiếng, tự phát `plays` lượt rồi báo `onDone`; không nút, không thanh tua.
// Video lỗi hoặc đứng hình STALL_MS ⇒ `onFail` để nơi gọi bỏ qua. `paused`: dừng tại chỗ (lúc màn chúc mừng che lên).
// YouTube: không nạp script IFrame API (CSP script-src chỉ 'self'). iframe bật `enablejsapi=1` tự báo trạng thái qua postMessage
// khi trang cha gửi tin "listening" – đúng giao thức mà script đó dùng. Không nghe được gì thì đi tiếp sau YT_SILENT_MS;
// nghe được thì một video chiếm màn hình tối đa YT_MAX_MS (video dài, phát trực tiếp).

const STALL_MS = 15_000;
const YT_START_MS = 45_000; // lần đầu YouTube có thể chờ lâu hơn (nạp trình phát, quảng cáo)
const YT_SILENT_MS = 90_000;
const YT_MAX_MS = 5 * 60_000;
const YT_ORIGIN = "https://www.youtube-nocookie.com";
const YT_ENDED = 0;
const YT_PLAYING = 1;

type Props = { video: RecordVideo; title: string; plays: number; paused?: boolean; onDone: () => void; onFail: () => void };
type Inner = Omit<Props, "video">;

export function LoopPlayer({ video, ...rest }: Props) {
  const ytId = video.kind === "youtube" ? videoYoutubeId(video) : null;
  return ytId ? <YoutubeLoop key={ytId} id={ytId} {...rest} /> : <FileLoop url={video.url} {...rest} />;
}

/** Giá trị mới nhất của props cho các bộ nghe sống suốt đời trình phát. */
function useLatest<T>(value: T) {
  const ref = useRef(value);
  useEffect(() => {
    ref.current = value;
  });
  return ref;
}

function FileLoop({ url, title, paused = false, ...rest }: Inner & { url: string }) {
  const vid = useRef<HTMLVideoElement>(null);
  const latest = useLatest({ ...rest, paused });

  useEffect(() => {
    const v = vid.current;
    if (!v) return;
    let count = 0;
    let over = false;
    let lastTime = -1;
    let lastMove = performance.now();
    const finish = (how: "onDone" | "onFail") => {
      if (over) return;
      over = true;
      latest.current[how]();
    };
    const onEnded = () => {
      count += 1;
      if (count >= latest.current.plays) {
        finish("onDone");
        return;
      }
      v.currentTime = 0;
      void v.play().catch(() => undefined); // không phát lại được ⇒ đồng hồ canh đứng hình bỏ qua
    };
    const onError = () => finish("onFail");
    v.addEventListener("ended", onEnded);
    v.addEventListener("error", onError);
    // Đặt src ở đây (không qua prop) để lúc gỡ trả được bộ giải mã và bộ đệm: trang mở nhiều ngày
    v.src = url;
    const watch = window.setInterval(() => {
      const now = performance.now();
      if (latest.current.paused || document.hidden || v.currentTime !== lastTime) {
        lastTime = v.currentTime;
        lastMove = now;
      } else if (now - lastMove >= STALL_MS) finish("onFail");
      else if (v.paused) void v.play().catch(() => undefined);
    }, 1000);
    return () => {
      window.clearInterval(watch);
      v.removeEventListener("ended", onEnded);
      v.removeEventListener("error", onError);
      v.removeAttribute("src");
      v.load();
    };
  }, [url, latest]);

  useEffect(() => {
    if (paused) vid.current?.pause();
    else void vid.current?.play().catch(() => undefined);
  }, [url, paused]);

  return <video ref={vid} muted playsInline disablePictureInPicture disableRemotePlayback preload="auto" aria-label={title} className="absolute inset-0 size-full bg-black object-contain" />;
}

function YoutubeLoop({ id, title, paused = false, ...rest }: Inner & { id: string }) {
  const frame = useRef<HTMLIFrameElement>(null);
  const latest = useLatest({ ...rest, paused });
  const command = useRef<(func: string, args?: unknown[]) => void>(() => undefined);

  useEffect(() => {
    const el = frame.current;
    if (!el) return;
    let loaded = false;
    let heard = false;
    let over = false;
    let count = 0;
    let state = -1;
    let time = -1;
    let still = 0; // số giây liền không tiến triển
    let played = 0; // số giây đã chiếm màn hình
    const post = (msg: object) => {
      if (loaded) el.contentWindow?.postMessage(JSON.stringify({ id: "tv", channel: "widget", ...msg }), YT_ORIGIN);
    };
    const run = (func: string, args: unknown[] = []) => post({ event: "command", func, args });
    command.current = run;
    const finish = (how: "onDone" | "onFail") => {
      if (over) return;
      over = true;
      latest.current[how]();
    };
    const onState = (next: number) => {
      if (next === state) return;
      state = next;
      // Lệnh dừng gửi lúc iframe chưa nạp xong bị mất, rồi autoplay tự chạy dưới màn chúc mừng ⇒ dừng lại khi thấy nó chạy
      if (next === YT_PLAYING && latest.current.paused) run("pauseVideo");
      if (next !== YT_ENDED) return;
      count += 1;
      if (count >= latest.current.plays) {
        finish("onDone");
        return;
      }
      run("seekTo", [0, true]);
      run("playVideo");
    };
    const onMessage = (e: MessageEvent) => {
      if (e.source !== el.contentWindow || e.origin !== YT_ORIGIN) return;
      let msg: { event?: string; info?: unknown };
      try {
        msg = JSON.parse(String(e.data));
      } catch {
        return;
      }
      if (!heard) {
        heard = true;
        for (const name of ["onStateChange", "onError"]) run("addEventListener", [name]);
      }
      if (msg.event === "onError") finish("onFail");
      else if (msg.event === "onStateChange" && typeof msg.info === "number") onState(msg.info);
      else if (msg.info && typeof msg.info === "object") {
        const info = msg.info as { playerState?: number; currentTime?: number };
        if (typeof info.currentTime === "number" && info.currentTime !== time) {
          time = info.currentTime;
          still = 0;
        }
        if (typeof info.playerState === "number") onState(info.playerState);
      }
    };
    const onLoad = () => {
      loaded = true;
      post({ event: "listening" });
    };
    el.addEventListener("load", onLoad);
    window.addEventListener("message", onMessage);
    const watch = window.setInterval(() => {
      if (!heard) post({ event: "listening" });
      if (latest.current.paused || document.hidden) return;
      still += 1;
      played += 1;
      if (heard && still * 1000 >= (time > 0 ? STALL_MS : YT_START_MS)) finish("onFail");
      else if (played * 1000 >= (heard ? YT_MAX_MS : YT_SILENT_MS)) finish("onDone");
    }, 1000);
    return () => {
      window.clearInterval(watch);
      window.removeEventListener("message", onMessage);
      el.removeEventListener("load", onLoad);
      command.current = () => undefined;
    };
  }, [id, latest]);

  useEffect(() => {
    command.current(paused ? "pauseVideo" : "playVideo");
  }, [paused]);

  const src = `${youtubeEmbed(id)}&mute=1&controls=0&disablekb=1&fs=0&iv_load_policy=3&enablejsapi=1&origin=${encodeURIComponent(window.location.origin)}`;
  // referrerPolicy: YouTube từ chối phát khi không có Referer; chỉ gửi tên miền, không kèm đường dẫn (link /tv có mã)
  // pointer-events-none: rê chuột không làm hiện nút của YouTube, và con trỏ vẫn ẩn được
  return <iframe ref={frame} src={src} title={title} allow="autoplay; encrypted-media" referrerPolicy="strict-origin" className="pointer-events-none absolute inset-0 size-full border-0" />;
}
