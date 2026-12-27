"""Phase 7: Facebook Reels (facebook_publish.py). Contract in providers.py."""
import facebook_publish


def perform(provider, task, state, step):
    return facebook_publish.run(provider, task, state, step, facebook_publish.build_job,
                                facebook_publish.open_site)
