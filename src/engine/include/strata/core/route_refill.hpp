#pragma once
#include <cstdio>

#include "strata/core/adapt_rank.hpp"

namespace strata::core {

// A loan has already removed these slots from the live residency table. Only
// change *which* RAM rows will be copied back. Never change a slot's layer,
// size, or the number of copies, and leave every live assignment alone.
inline size_t rank_refill(std::vector<std::pair<int32_t, int32_t>>& loan,
                          const std::vector<int32_t>& live, const PromptRouteHist& h,
                          int bonus_per_mille) {
    const int64_t ne = h.n_expert;
    if (loan.empty() || ne <= 0 || h.n_layers <= 0 || live.size() != h.hist.size() ||
        h.rows.size() != (size_t)h.n_layers || live.size() != (size_t)(ne * h.n_layers)) return 0;
    std::vector<std::vector<size_t>> by_layer((size_t)h.n_layers);
    std::vector<bool> original(live.size());
    for (size_t j = 0; j < loan.size(); ++j) {
        const auto [id, slot] = loan[j];
        if (slot < 0 || id < 0 || (size_t)id >= live.size() || live[id] != -1 || original[id]) return 0;
        by_layer[id / ne].push_back(j);
        original[id] = true;
    }
    size_t changed = 0;
    std::vector<int32_t> newcomers;
    std::vector<size_t> victims;
    for (int64_t layer = 0; layer < h.n_layers; ++layer) {
        if (h.rows[layer] <= 0 || by_layer[layer].empty()) continue;
        newcomers.clear();
        victims = by_layer[layer];
        for (int64_t i = layer * ne; i < (layer+1) * ne; ++i)
            if (live[i] == -1 && !original[i] && h.hist[i]) newcomers.push_back((int32_t)i);
        std::sort(newcomers.begin(), newcomers.end(), [&](int32_t a, int32_t b) {
            return h.hist[a] != h.hist[b] ? h.hist[a] > h.hist[b] : a < b;
        });
        std::sort(victims.begin(), victims.end(), [&](size_t a, size_t b) {
            const auto x = h.hist[loan[a].first], y = h.hist[loan[b].first];
            return x != y ? x < y : loan[a].second > loan[b].second;
        });
        const int64_t margin = (int64_t)bonus_per_mille * h.rows[layer];
        for (size_t j = 0; j < std::min(victims.size(), newcomers.size()); ++j) {
            auto& old = loan[victims[j]].first;
            const int64_t delta = (int64_t)h.hist[newcomers[j]] - h.hist[old];
            if (delta * 1000 <= margin) break;
            old = newcomers[j];
            ++changed;
        }
    }
    return changed;
}

struct RouteRefill {
    PromptRouteHist routes;
    int bonus = 0;
    bool active = false;
    void init(bool supported, int64_t layers, int64_t experts) {
        const char* v = std::getenv("STRATA_REFILL_ROUTES");
        active = supported && v && v[0] == '1';
        if (!active) return;
        const char* b = std::getenv("STRATA_REFILL_BONUS");
        bonus = b ? std::clamp(std::atoi(b), 0, 1000) : 0;
        routes.reset(layers, experts);
    }
    void reset() {
        if (active) routes.reset(routes.n_layers, routes.n_expert);
    }
    void apply(std::vector<std::pair<int32_t, int32_t>>& loan, const std::vector<int32_t>& live) const {
        if (!active || loan.empty() || routes.tokens() <= 0) return;
        const size_t changed = rank_refill(loan, live, routes, bonus);
        std::fprintf(stderr, "strata route refill: %zu of %zu lent slots changed (%lld tokens, bonus %d/1000)\n",
                     changed, loan.size(), (long long)routes.tokens(), bonus);
    }
};

} // namespace strata::core
