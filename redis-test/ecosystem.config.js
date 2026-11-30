
module.exports = {
  apps: [
    {
      name: "agent-listener",
      script: "./agent_one.py",
      cwd: "/Users/osman/Documents/Projects/mas-project/redis-test",
      interpreter: "/Users/osman/Documents/Projects/mas-project/.venv/bin/python",
      autorestart: true
    },
    {
      name: "agent-talker",
      script: "./agent_two.py",
      cwd: "/Users/osman/Documents/Projects/mas-project/redis-test",
      interpreter: "/Users/osman/Documents/Projects/mas-project/.venv/bin/python",
      autorestart: true
    }
  ]
};
