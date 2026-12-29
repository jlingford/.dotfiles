return {
  {
    "anomalyco/blood",
    lazy = false,
    config = function(plugin)
      vim.opt.rtp:append(plugin.dir .. "/editors/nvim")
      vim.cmd("runtime! ftdetect/blood.lua")

      vim.api.nvim_create_autocmd("User", {
        group = vim.api.nvim_create_augroup("blood_treesitter", { clear = true }),
        pattern = "TSUpdate",
        callback = function()
          require("nvim-treesitter.parsers").blood = {
            install_info = {
              url = "https://github.com/anomalyco/tree-sitter-blood",
            },
          }
        end,
      })
    end,
  },
  {
    "nvim-treesitter/nvim-treesitter",
    opts = {
      ensure_installed = { "blood" },
    },
  },
  {
    "neovim/nvim-lspconfig",
    opts = {
      servers = {
        blood = {
          mason = false,
        },
      },
    },
  },
}
