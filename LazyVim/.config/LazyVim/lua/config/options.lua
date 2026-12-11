-- Options are automatically loaded before lazy.nvim startup
-- Default options that are always set: https://github.com/LazyVim/LazyVim/blob/main/lua/lazyvim/config/options.lua
-- Add any additional options here
local opt = vim.opt

opt.formatoptions = "jcroqlnt" -- tcqj
opt.grepformat = "%f:%l:%c:%m"
opt.grepprg = "rg --vimgrep"
opt.shiftwidth = 4 -- Size of an indent
opt.smartindent = true -- Insert indents automatically
opt.spelllang = "en_au"
opt.splitbelow = true -- Put new windows below current
opt.splitright = true -- Put new windows right of current
opt.splitkeep = "screen"
opt.tabstop = 4 -- Number of spaces tabs count for
opt.wildmode = "longest:full,full" -- Command-line completion modes
-- opt.background = "dark"
-- vim.global.colors_name = "catppuccin-mocha"

-- Only use OSC 52 over SSH; locally Neovim auto-detects wl-clipboard.
-- OSC 52 paste queries the terminal and blocks ("Waiting for OSC 52 response")
-- when the terminal/tmux doesn't answer, so paste from the unnamed register instead.
if vim.env.SSH_TTY then
  local osc52 = require("vim.ui.clipboard.osc52")
  local function paste()
    return { vim.fn.split(vim.fn.getreg(""), "\n"), vim.fn.getregtype("") }
  end
  vim.g.clipboard = {
    name = "OSC 52 (copy only)",
    copy = { ["+"] = osc52.copy("+"), ["*"] = osc52.copy("*") },
    paste = { ["+"] = paste, ["*"] = paste },
  }
end

-- Optional: Enable unnamedplus so default yanks also copy to system clipboard
opt.clipboard:append("unnamedplus")
