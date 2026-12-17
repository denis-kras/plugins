# denis-kras plugins

A Claude Code plugin marketplace.

| Plugin | What it does |
|---|---|
| [ecotier](https://github.com/denis-kras/ecotier) | Routes each unit of work to the cheapest model tier that can do it well, with the session model as a ceiling. |
| [ecotier-limits](ecotier-limits) | Add-on for ecotier's Eco-Fable mode: tells the session which plan limit is further along. `/ecotier:enable-eco-fable` offers to install it. |

Add the marketplace and install a plugin:

```
claude plugin marketplace add denis-kras/plugins
claude plugin install ecotier@denis-kras
```

Claude Code leaves auto-update off for third-party marketplaces such as this one. To get new versions automatically, run `/plugin` in a session, open the **Marketplaces** tab, select `denis-kras` and turn auto-update on. Otherwise update by hand with `claude plugin update ecotier@denis-kras`.

Each plugin's own repository has its documentation and a changelog.
