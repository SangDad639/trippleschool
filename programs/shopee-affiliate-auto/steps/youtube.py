"""Phase 7: YouTube Shorts (youtube_publish.py). Contract in providers.py."""
import facebook_publish
import youtube_publish


def perform(provider, task, state, step):
    return facebook_publish.run(provider, task, state, step, youtube_publish.build_job,
                                youtube_publish.open_site)
