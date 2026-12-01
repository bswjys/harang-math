#!/usr/bin/env python3
"""받아쓰기·영어 MP3의 꼬리 무음을 잘라 냅니다 (다시 인코딩 없이 프레임 단위로 자름).

edge-tts는 짧은 낱말도 1.87초짜리 파일로 만들어서, 낱말이 끝난 뒤 1.4초가 넘는
무음이 남습니다. 그 무음 때문에 '재생 중' 표시가 한참 뒤에야 풀리고, 연타하면
무음 구간이 '멈추기'로 잡혔습니다. 소리(마지막 음) 뒤 0.32초만 남기고 잘라 냅니다.

사용: python3 tools/trim_audio.py [--dry]
 · 다시 인코딩하지 않고 MP3 프레임 경계에서 자르므로 소리는 그대로입니다.
 · audio/dict, audio/eng 의 index.json size 값도 함께 갱신합니다.
"""
import json
import os
import sys

import miniaudio
import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
DIRS = [os.path.join(ROOT, 'audio', 'dict'), os.path.join(ROOT, 'audio', 'eng')]
MARGIN = 0.32          # 마지막 소리 뒤에 남길 여유(초)
TAIL_MAX = 0.60        # 이미 이보다 짧으면 그대로 둠
TH = 0.02              # 무음 판정 (최대 진폭)

BR_V1 = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]
BR_V2 = [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]
SR = {1: {0: 44100, 1: 48000, 2: 32000}, 2: {0: 22050, 1: 24000, 2: 16000}, 25: {0: 11025, 1: 12000, 2: 8000}}


def skip_id3(buf):
    if buf[:3] == b'ID3' and len(buf) >= 10:
        size = (buf[6] << 21) | (buf[7] << 14) | (buf[8] << 7) | buf[9]
        return 10 + size
    return 0


def frames(buf):
    """[(offset, length, seconds)] — MP3 프레임 목록 (첫 프레임부터 연속된 것만)"""
    i = skip_id3(buf)
    out = []
    n = len(buf)
    while i + 4 <= n:
        if buf[i] != 0xFF or (buf[i + 1] & 0xE0) != 0xE0:
            break
        ver = (buf[i + 1] >> 3) & 3
        layer = (buf[i + 1] >> 1) & 3
        bri = (buf[i + 2] >> 4) & 15
        sri = (buf[i + 2] >> 2) & 3
        pad = (buf[i + 2] >> 1) & 1
        v = {3: 1, 2: 2, 0: 25}.get(ver)
        if v is None or layer != 1 or bri == 0 or bri == 15 or sri == 3:
            break
        if v == 1:
            br, spf = BR_V1[bri], 1152
        else:
            br, spf = BR_V2[bri], 576
        length = (144 if v == 1 else 72) * br * 1000 // SR[v][sri] + pad
        if length <= 4 or i + length > n:
            break
        out.append((i, length, spf / SR[v][sri]))
        i += length
    return out


def pcm(path):
    d = miniaudio.decode_file(path, output_format=miniaudio.SampleFormat.FLOAT32, nchannels=1, sample_rate=16000)
    return np.frombuffer(d.samples, dtype=np.float32).copy()


def speech_end(a, sr=16000):
    win = sr // 100                      # 10ms
    amps = [float(np.max(np.abs(a[i:i + win]))) for i in range(0, len(a) - win + 1, win)]
    last = 0
    for i, x in enumerate(amps):
        if x > TH:
            last = i + 1
    return last * win / sr


def main():
    dry = '--dry' in sys.argv
    total_before = total_after = 0
    changed = 0
    for d in DIRS:
        idx_path = os.path.join(d, 'index.json')
        index = json.load(open(idx_path, encoding='utf-8'))
        for name in sorted(os.listdir(d)):
            if not name.endswith('.mp3'):
                continue
            path = os.path.join(d, name)
            band = os.path.getsize(path)
            buf = open(path, 'rb').read()
            fr = frames(buf)
            if not fr:
                print('  SKIP (프레임 없음)', name)
                continue
            audio = pcm(path)
            dur = len(audio) / 16000
            end = speech_end(audio)
            tail = dur - end
            total_before += band
            if tail <= TAIL_MAX:
                total_after += band
                continue
            keep_t = min(dur, end + MARGIN)
            acc, keep_n = 0.0, 0
            for _, _, sec in fr:
                if acc + sec > keep_t:
                    break
                acc += sec
                keep_n = max(keep_n, 0) + 1
            keep_n = max(1, keep_n)
            cut_at = fr[keep_n - 1][0] + fr[keep_n - 1][1]
            new = buf[:cut_at]
            # 검증: 잘린 파일이 원본 앞부분과 같은 소리인지
            try:
                new_audio = miniaudio.decode(bytes(new), output_format=miniaudio.SampleFormat.FLOAT32,
                                             nchannels=1, sample_rate=16000)
                na = np.frombuffer(new_audio.samples, dtype=np.float32)
                ok = len(na) > 0.2 * 16000 and np.allclose(na[:min(len(na), 16000)], audio[:min(len(na), 16000)], atol=1e-4)
            except Exception as e:               # 복호화 실패 → 원본 유지
                print('  FAIL 복호화', name, e)
                total_after += band
                continue
            if not ok:
                print('  FAIL 음원 불일치', name)
                total_after += band
                continue
            new_dur = len(na) / 16000
            if new_dur < end * 0.9:              # 소리가 잘렸으면 원본 유지
                print('  FAIL 소리 잘림', name, round(new_dur, 2), round(end, 2))
                total_after += band
                continue
            total_after += len(new)
            changed += 1
            if not dry:
                open(path, 'wb').write(new)
                key = name[:-4]
                if key in index:
                    index[key]['size'] = len(new)
                print(f'  {name}: {dur:.2f}s → {new_dur:.2f}s  ({band} → {len(new)} bytes)')
        if not dry:
            with open(idx_path, 'w', encoding='utf-8') as f:
                json.dump(index, f, ensure_ascii=False, indent=1)
    print(f'자른 파일 {changed}개 · {total_before/1024:.0f}KB → {total_after/1024:.0f}KB'
          + (' (모의 실행)' if dry else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
