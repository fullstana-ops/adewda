from flask import Flask, request, jsonify
from flask_cors import CORS
from yandex_music import Client
import os

app = Flask(__name__)
CORS(app)

TOKEN = os.environ.get("YM_TOKEN", "").strip()
client = None

def get_client():
    global client
    if client is None:
        if not TOKEN:
            raise RuntimeError("YM_TOKEN is not set")
        client = Client(TOKEN).init()
    return client

def track_to_dict(t):
    artists = ", ".join([a.name for a in (t.artists or []) if getattr(a, "name", None)]) or "Unknown"
    cover = ""
    try:
        cover = t.get_cover_url("300x300") or ""
        if cover.startswith("//"):
            cover = "https:" + cover
        elif cover and not cover.startswith("http"):
            cover = "https://" + cover
    except Exception:
        cover = ""
    return {
        "id": f"{t.id}:{t.albums[0].id}" if t.albums else str(t.id),
        "title": t.title or "Без названия",
        "artist": artists,
        "duration": int(t.duration_ms / 1000) if t.duration_ms else 0,
        "cover": cover,
        "source": "Yandex Music"
    }

@app.get("/api/health")
def health():
    return jsonify({"ok": True, "hasToken": bool(TOKEN)})

@app.after_request
def no_cache(resp):
    resp.headers["Cache-Control"] = "no-store"
    return resp

@app.get("/api/search")
def search():
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"tracks": []})
    c = get_client()
    tracks = []
    seen = set()

    def add_results(results):
        for t in (results or []):
            try:
                key = str(t.id)
                if key in seen:
                    continue
                seen.add(key)
                tracks.append(track_to_dict(t))
            except Exception:
                pass

    # main track search (multiple pages)
    for page in range(0, 3):
        try:
            res = c.search(q, type_="track", page=page)
            if res and res.tracks and res.tracks.results:
                add_results(res.tracks.results)
            else:
                break
        except Exception:
            break

    # also try artist search then artist tracks
    try:
        ar = c.search(q, type_="artist")
        if ar and ar.artists and ar.artists.results:
            artist = ar.artists.results[0]
            # direct tracks
            try:
                at = artist.get_tracks(page_size=50)
                if at:
                    add_results(at)
            except Exception:
                pass
            # popular tracks fallback
            try:
                popular = artist.get_tracks(page=0, page_size=50)
                if popular:
                    add_results(popular)
            except Exception:
                pass
    except Exception:
        pass

    return jsonify({"tracks": tracks[:120]})

@app.get("/api/stream")
def stream():
    track_id = (request.args.get("id") or "").strip()
    if not track_id:
        return jsonify({"error": "id required"}), 400
    c = get_client()
    tracks = c.tracks([track_id])
    if not tracks:
        return jsonify({"error": "not found"}), 404
    t = tracks[0]
    info = t.get_download_info(get_direct_links=True)
    if not info:
        return jsonify({"error": "no download info"}), 404
    # pick best bitrate mp3
    best = sorted(info, key=lambda x: (x.codec == "mp3", x.bitrate_in_kbps or 0), reverse=True)[0]
    direct = best.get_direct_link()
    return jsonify({"url": direct, "codec": best.codec, "bitrate": best.bitrate_in_kbps})

if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", "8090"))
    app.run(host="0.0.0.0", port=port, debug=False)



