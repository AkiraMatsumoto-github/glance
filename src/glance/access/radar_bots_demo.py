"""デモ用の、Cloudflare Radar のボットの一覧の写し（glance/access/bots.py）。

2026-11-29 に GET /radar/bots（全1,612件。UA の型があるのは854件）から、デモの UA に合うものだけを写した。形は API の result.bots と同じ。
Radar の一覧に無いボットもある（PerplexityBot は無く、Slackbot は型が「Slackbot 1.0」なので Slackbot-LinkExpanding には合わない）。
"""

RADAR_BOTS = [
    {"slug": "google", "name": "GoogleBot", "operator": "Google",
     "categories": ["SEARCH_ENGINE_CRAWLER", "AI_CRAWLER"], "userAgentPatterns": ["Googlebot/"]},
    {"slug": "googlebotimages", "name": "Google Images", "operator": "Google",
     "categories": ["SEARCH_ENGINE_CRAWLER"], "userAgentPatterns": ["Googlebot-Image"]},
    {"slug": "google-other", "name": "GoogleOther", "operator": "Google",
     "categories": ["AI_CRAWLER"], "userAgentPatterns": ["GoogleOther"]},
    {"slug": "bing", "name": "BingBot", "operator": "Microsoft",
     "categories": ["SEARCH_ENGINE_CRAWLER", "AI_CRAWLER"], "userAgentPatterns": ["bingbot/"]},
    {"slug": "gptbot", "name": "GPTBot", "operator": "OpenAI", "categories": ["AI_CRAWLER"], "userAgentPatterns": ["GPTBot"]},
    {"slug": "oai-searchbot", "name": "OAI-SearchBot", "operator": "OpenAI",
     "categories": ["SEARCH_ENGINE_CRAWLER"], "userAgentPatterns": ["OAI-SearchBot"]},
    {"slug": "chatgpt-user", "name": "ChatGPT-User", "operator": "OpenAI",
     "categories": ["AI_ASSISTANT"], "userAgentPatterns": ["ChatGPT-User"]},
    {"slug": "claude-anthropic", "name": "Claude", "operator": "Anthropic",
     "categories": ["AI_CRAWLER"], "userAgentPatterns": ["ClaudeBot"]},
    {"slug": "claude-searchbot", "name": "Claude-SearchBot", "operator": "Anthropic",
     "categories": ["SEARCH_ENGINE_CRAWLER"], "userAgentPatterns": ["Claude-SearchBot"]},
    {"slug": "semrush-bl", "name": "SemrushBotBacklinks", "operator": "Semrush",
     "categories": ["SEARCH_ENGINE_OPTIMIZATION"], "userAgentPatterns": ["SemrushBot/"]},
    {"slug": "ahrefsbot", "name": "AhrefsBot", "operator": "Ahrefs",
     "categories": ["SEARCH_ENGINE_OPTIMIZATION"], "userAgentPatterns": ["AhrefsBot"]},
    {"slug": "facebook", "name": "FacebookExternalHit", "operator": "Meta",
     "categories": ["PAGE_PREVIEW"], "userAgentPatterns": ["facebookexternalhit"]},
    {"slug": "slackbot", "name": "Slackbot", "operator": "Slack",
     "categories": ["MONITORING_AND_ANALYTICS"], "userAgentPatterns": ["Slackbot 1.0"]},
]
