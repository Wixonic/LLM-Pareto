# LLM Pareto

> State-of-the-Art pareto frontier charts for LLMs

[![Wakatime](https://wakatime.com/badge/github/Wixonic/FLow.svg?style=flat)](https://wakatime.com/badge/github/Wixonic/FLow)
[![Contributors](https://img.shields.io/github/contributors/Wixonic/FLow?color=%2308F&label=Contributors)](https://github.com/Wixonic/FLow/graphs/contributors)
[![License](https://img.shields.io/badge/License-Wixonic%20Non--Commercial%20License-%23555.svg)](https://wixonic.fr/license/by-nc-sa-icons)

> [!CAUTION] Disclaimer
> Estimated scores and costs (for example `pareto.estimated` and `pareto.floor`) are **approximations**.
> Prices change frequently, may be incomplete or unavailable for some models, and should be checked with the providers before any decision.
> 
> **The data shown in these charts is not mine.**
> It comes from [third-party sources](#sources) and belongs to them. Please refer to the original sources.

## Installation

```bash
./install.sh
```

## Usage

```bash
./run.sh
```

## Generated charts

- `pareto.svg` / `.png`: QuelleIA score vs. AA cost per task
- `pareto.floor.svg` / `.png`: QuelleIA score vs. AA cost per task **estimated** with OpenRouter `:floor` prices
- `pareto.estimated.svg` / `.png`: **Estimated** QuelleIA score vs. AA cost per task, for each reasoning effort
- `pareto.aa.svg` / `.png`: QuelleIA score vs. AA index

## Sources

[QuelleIA](https://quelleia.com), [AA](https://artificialanalysis.ai), [OpenRouter](https://openrouter.ai), and [models.dev](https://models.dev).

## Charts

### `pareto.svg`

![Unavailable](pareto.svg)

### `pareto.floor.svg`

![Unavailable](pareto.floor.svg)

### `pareto.estimated.svg`

![Unavailable](pareto.estimated.svg)

### `pareto.aa.svg`

![Unavailable](pareto.aa.svg)