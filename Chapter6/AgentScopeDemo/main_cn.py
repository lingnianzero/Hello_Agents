# -*- coding: utf-8 -*-
"""
三国狼人杀 - 基于AgentScope的中文版狼人杀游戏
融合三国演义角色和传统狼人杀玩法
"""
import asyncio
import json
import os
import random
import re
from typing import List, Dict, Optional, Any
from dotenv import load_dotenv

load_dotenv() 

from agentscope.agent import ReActAgent
from agentscope.model import DashScopeChatModel
from agentscope.pipeline import MsgHub
from agentscope.formatter import DashScopeMultiAgentFormatter

from prompt_cn import ChinesePrompts
from game_roles import GameRoles
from structured_output_cn import (
    DiscussionModelCN,
    get_vote_model_cn,
    WitchActionModelCN,
    get_seer_model_cn,
    get_hunter_model_cn,
    WerewolfKillModelCN
)
from utils_cn import (
    check_winning_cn,
    majority_vote_cn,
    get_chinese_name,
    format_player_list,
    GameModerator,
    MAX_GAME_ROUND,
    MAX_DISCUSSION_ROUND,
)


class ThreeKingdomsWerewolfGame:
    """三国狼人杀游戏主类"""
    
    def __init__(self):
        self.players: Dict[str, ReActAgent] = {}
        self.roles: Dict[str, str] = {}
        self.moderator = GameModerator()
        self.alive_players: List[ReActAgent] = []
        self.werewolves: List[ReActAgent] = []
        self.villagers: List[ReActAgent] = []
        self.seer: List[ReActAgent] = []
        self.witch: List[ReActAgent] = []
        self.hunter: List[ReActAgent] = []
        
        # 女巫道具状态
        self.witch_has_antidote = True
        self.witch_has_poison = True

    @staticmethod
    def _extract_json_from_text(text: str) -> Optional[Dict[str, Any]]:
        """从模型文本中提取第一个 JSON 对象。"""
        if not text:
            return None
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            return None

    async def _safe_structured_call(
        self,
        agent: ReActAgent,
        structured_model: Any,
        prompt_msg: Optional[Any] = None,
        retries: int = 1,
    ) -> Optional[Dict[str, Any]]:
        """统一结构化调用：优先 metadata，失败时尝试从文本提取 JSON。"""
        for _ in range(retries + 1):
            previous_console_state = getattr(agent, "_disable_console_output", False)
            agent._disable_console_output = True
            try:
                if prompt_msg is None:
                    msg = await agent(structured_model=structured_model)
                else:
                    msg = await agent(prompt_msg, structured_model=structured_model)
            except asyncio.CancelledError:
                return None
            except TypeError as e:
                # AgentScope 在中断时会调用 handle_interrupt(*args, **kwargs)，
                # ReActAgent.handle_interrupt 不接受 structured_model 参数。
                # 遇到该已知异常时返回 None，避免整局游戏崩溃。
                if (
                    "handle_interrupt" in str(e)
                    and "structured_model" in str(e)
                ):
                    return None
                raise
            except AttributeError as e:
                # 兼容 AgentScope 内部 _acting 对 chunk.metadata 未做空值保护的问题。
                # 当模型/工具块返回 metadata=None 时，这里会抛出
                # "'NoneType' object has no attribute 'get'"。
                # 该角色本轮按解析失败处理，避免整局崩溃。
                if (
                    "NoneType" in str(e)
                    and "get" in str(e)
                ):
                    return None
                raise
            except Exception as e:
                # 结构化链路兜底：单个角色失败不应中断整局流程。
                print(f"⚠️ {agent.name} 结构化调用异常，按失败处理：{e}")
                return None
            finally:
                agent._disable_console_output = previous_console_state

            if msg is None:
                continue

            metadata = getattr(msg, "metadata", None)
            if isinstance(metadata, dict) and metadata:
                return metadata

            content = getattr(msg, "content", "")
            parsed = self._extract_json_from_text(str(content))
            if parsed:
                return parsed

        return None
        
    async def create_player(self, role: str, character: str) -> ReActAgent:
        """创建具有三国背景的玩家"""
        name = get_chinese_name(character)
        self.roles[name] = role
        
        agent = ReActAgent(
            name=name,
            sys_prompt=ChinesePrompts.get_role_prompt(role, character),
            model=DashScopeChatModel(
                model_name="qwen-max",
                api_key=os.environ["DASHSCOPE_API_KEY"],
                enable_thinking=True,
            ),
            formatter=DashScopeMultiAgentFormatter(),
        )
        
        # 角色身份确认
        await agent.observe(
            await self.moderator.announce(
                f"【{name}】你在这场三国狼人杀中扮演{GameRoles.get_role_desc(role)}，"
                f"你的角色是{character}。{GameRoles.get_role_ability(role)}"
            )
        )
        
        self.players[name] = agent
        return agent
    
    async def setup_game(self, player_count: int = 6):
        """设置游戏"""
        print("🎮 开始设置三国狼人杀游戏...")
        
        # 获取角色配置
        roles = GameRoles.get_standard_setup(player_count)
        characters = random.sample([
            "刘备", "关羽", "张飞", "诸葛亮", "赵云",
            "曹操", "司马懿", "周瑜", "孙权"
        ], player_count)
        
        # 创建玩家
        for i, (role, character) in enumerate(zip(roles, characters)):
            agent = await self.create_player(role, character)
            self.alive_players.append(agent)
            
            # 分配到对应阵营
            if role == "狼人":
                self.werewolves.append(agent)
            elif role == "预言家":
                self.seer.append(agent)
            elif role == "女巫":
                self.witch.append(agent)
            elif role == "猎人":
                self.hunter.append(agent)
            else:
                self.villagers.append(agent)
        
        # 游戏开始公告
        await self.moderator.announce(
            f"三国狼人杀游戏开始！参与者：{format_player_list(self.alive_players)}"
        )
        
        print(f"✅ 游戏设置完成，共{len(self.alive_players)}名玩家")
    
    async def werewolf_phase(self, round_num: int):
        """狼人阶段"""
        if not self.werewolves:
            return None
            
        await self.moderator.announce(f"🐺 狼人请睁眼，选择今晚要击杀的目标...")
        
        alive_names = format_player_list(self.alive_players)
        # 狼人讨论
        async with MsgHub(
            self.werewolves,
            enable_auto_broadcast=True,
            announcement=await self.moderator.announce(
                f"狼人们，请讨论今晚的击杀目标。存活玩家：{alive_names}"
            ),
        ):
            # 讨论阶段
            for _ in range(MAX_DISCUSSION_ROUND):
                for wolf in self.werewolves:
                    await wolf()
            
            # 投票击杀
            prompt = await self.moderator.announce(f"请选择今晚击杀目标（可选：{alive_names}）")
            votes = {}
            valid_targets = [p.name for p in self.alive_players if p.name not in [w.name for w in self.werewolves]]
            for wolf in self.werewolves:
                kill_vote = await self._safe_structured_call(
                    wolf,
                    WerewolfKillModelCN,
                    prompt_msg=prompt,
                    retries=1,
                )
                if kill_vote and kill_vote.get("target") in valid_targets:
                    votes[wolf.name] = kill_vote.get("target")
                    print(
                        f"【狼人投票】{wolf.name} -> {kill_vote.get('target')} "
                        f"策略={kill_vote.get('kill_strategy')}"
                    )
                else:
                    print(f"⚠️ {wolf.name} 的击杀投票无效,随机选择目标")
                    votes[wolf.name] = random.choice(valid_targets) if valid_targets else None
            
            killed_player, _ = majority_vote_cn(votes)
            return killed_player
    
    async def seer_phase(self):
        """预言家阶段"""
        if not self.seer:
            return
            
        seer_agent = self.seer[0]
        await self.moderator.announce("🔮 预言家请睁眼，选择要查验的玩家...")
        
        check_result = await self._safe_structured_call(
            seer_agent,
            get_seer_model_cn(self.alive_players),
            retries=1,
        )

        # 检查返回结果是否有效
        if not check_result:
            print(f"⚠️ 预言家查验失败,跳过此阶段")
            return

        target_name = check_result.get("target")
        if not target_name:
            print(f"⚠️ 预言家未选择查验目标,跳过此阶段")
            return

        target_role = self.roles.get(target_name, "村民")
        
        # 告知预言家结果
        result_msg = f"查验结果：{target_name}是{'狼人' if target_role == '狼人' else '好人'}"
        await seer_agent.observe(await self.moderator.announce(result_msg))
    
    async def witch_phase(self, killed_player: str):
        """女巫阶段"""
        if not self.witch:
            return killed_player, None
            
        witch_agent = self.witch[0]
        await self.moderator.announce("🧙‍♀️ 女巫请睁眼...")
        
        # 告知女巫死亡信息
        death_info = f"今晚{killed_player}被狼人击杀" if killed_player else "今晚平安无事"
        await witch_agent.observe(await self.moderator.announce(death_info))
        
        # 女巫行动
        witch_action = await self._safe_structured_call(
            witch_agent,
            WitchActionModelCN,
            retries=1,
        )

        saved_player = None
        poisoned_player = None

        # 检查返回结果是否有效
        if not witch_action:
            print(f"⚠️ 女巫行动失败,视为不使用技能")
        else:
            if witch_action.get("use_antidote") and self.witch_has_antidote:
                if killed_player:
                    saved_player = killed_player
                    self.witch_has_antidote = False
                    await witch_agent.observe(await self.moderator.announce(f"你使用解药救了{killed_player}"))

            if witch_action.get("use_poison") and self.witch_has_poison:
                poisoned_player = witch_action.get("target_name")
                if poisoned_player:
                    self.witch_has_poison = False
                    await witch_agent.observe(await self.moderator.announce(f"你使用毒药毒杀了{poisoned_player}"))
        
        # 确定最终死亡玩家
        final_killed = killed_player if not saved_player else None
        
        return final_killed, poisoned_player
    
    async def hunter_phase(self, shot_by_hunter: str):
        """猎人阶段"""
        if not self.hunter:
            return None
            
        hunter_agent = self.hunter[0]
        if hunter_agent.name == shot_by_hunter:
            await self.moderator.announce("🏹 猎人发动技能，可以带走一名玩家...")
            
            hunter_action = await self._safe_structured_call(
                hunter_agent,
                get_hunter_model_cn(self.alive_players),
                retries=1,
            )

            # 检查返回结果是否有效
            if not hunter_action:
                print(f"⚠️ 猎人技能使用失败,视为放弃开枪")
                return None

            if hunter_action.get("shoot"):
                target = hunter_action.get("target")
                if target:
                    await self.moderator.announce(f"猎人{hunter_agent.name}开枪带走了{target}")
                    return target
                else:
                    print(f"⚠️ 猎人选择开枪但未指定目标,视为放弃")
                    return None
        
        return None
    
    def update_alive_players(self, dead_players: List[str]):
        """更新存活玩家列表"""
        for dead_name in dead_players:
            if dead_name:
                # 从存活列表移除
                self.alive_players = [p for p in self.alive_players if p.name != dead_name]
                # 从各阵营移除
                self.werewolves = [p for p in self.werewolves if p.name != dead_name]
                self.villagers = [p for p in self.villagers if p.name != dead_name]
                self.seer = [p for p in self.seer if p.name != dead_name]
                self.witch = [p for p in self.witch if p.name != dead_name]
                self.hunter = [p for p in self.hunter if p.name != dead_name]
    
    async def day_phase(self, round_num: int):
        """白天阶段"""
        await self.moderator.day_announcement(round_num)
        
        # 讨论阶段
        async with MsgHub(
            self.alive_players,
            enable_auto_broadcast=True,
            announcement=await self.moderator.announce(
                f"现在开始自由讨论阶段。存活玩家：{format_player_list(self.alive_players)}"
            ),
        ):
            # 每人发言一轮
            for p in self.alive_players:
                await p()

            # 投票阶段
            prompt = await self.moderator.announce("现在进入投票阶段，请给出投票对象和理由。")
            vote_model = get_vote_model_cn(self.alive_players)

            # 统计投票
            votes = {}
            alive_names = {p.name for p in self.alive_players}
            for player in self.alive_players:
                vote_data = await self._safe_structured_call(
                    player,
                    vote_model,
                    prompt_msg=prompt,
                    retries=1,
                )
                if vote_data and vote_data.get("vote") in alive_names:
                    votes[player.name] = vote_data.get("vote")
                    print(
                        f"【投票记录】{player.name} -> {vote_data.get('vote')} "
                        f"(怀疑度={vote_data.get('suspicion_level')}): {vote_data.get('reason')}"
                    )
                else:
                    # 如果返回无效,默认弃票
                    print(f"⚠️ {player.name} 的投票无效,视为弃票")
                    votes[player.name] = None
            
            voted_out, vote_count = majority_vote_cn(votes)
            await self.moderator.vote_result_announcement(voted_out, vote_count)
            
            return voted_out
    
    async def run_game(self):
        """运行游戏主循环"""
        try:
            await self.setup_game()
            
            for round_num in range(1, MAX_GAME_ROUND + 1):
                print(f"\n🌙 === 第{round_num}轮游戏开始 ===")
                
                # 夜晚阶段
                await self.moderator.night_announcement(round_num)
                
                # 狼人击杀
                killed_player = await self.werewolf_phase(round_num)
                
                # 预言家查验
                await self.seer_phase()
                
                # 女巫行动
                final_killed, poisoned_player = await self.witch_phase(killed_player)
                
                # 更新死亡玩家
                night_deaths = [p for p in [final_killed, poisoned_player] if p]
                self.update_alive_players(night_deaths)
                
                # 死亡公告
                await self.moderator.death_announcement(night_deaths)
                
                # 检查胜利条件
                winner = check_winning_cn(self.alive_players, self.roles)
                if winner:
                    await self.moderator.game_over_announcement(winner)
                    return
                
                # 白天阶段
                voted_out = await self.day_phase(round_num)
                
                # 猎人技能
                hunter_shot = await self.hunter_phase(voted_out)
                
                # 更新死亡玩家
                day_deaths = [p for p in [voted_out, hunter_shot] if p]
                self.update_alive_players(day_deaths)
                
                # 检查胜利条件
                winner = check_winning_cn(self.alive_players, self.roles)
                if winner:
                    await self.moderator.game_over_announcement(winner)
                    return
                
                print(f"第{round_num}轮结束，存活玩家：{format_player_list(self.alive_players)}")
        
        except Exception as e:
            print(f"❌ 游戏运行出错：{e}")
            import traceback
            traceback.print_exc()


async def main():
    """主函数"""
    # 检查环境变量
    if "DASHSCOPE_API_KEY" not in os.environ:
        print("❌ 请设置环境变量 DASHSCOPE_API_KEY")
        return
    
    print("🎮 欢迎来到三国狼人杀！")
    
    # 创建并运行游戏
    game = ThreeKingdomsWerewolfGame()
    await game.run_game()


if __name__ == "__main__":
    asyncio.run(main())