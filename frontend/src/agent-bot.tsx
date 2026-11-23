import type { runLabels } from './preview'
import './agent-bot.css'

type BotStage = keyof typeof runLabels | 'idle' | 'waiting'

export function AgentBot({ stage, small = false }: { stage: BotStage; small?: boolean }) {
  return (
    <span className={small ? 'progress-art mini-bot' : 'progress-art'} data-status={stage} aria-hidden="true">
      <span className="bot" data-stage={stage}>
        <span className="bot-antenna" />
        <span className="bot-body" />
        <span className="bot-head"><span className="bot-eyes" /></span>
        <span className="bot-prop" />
      </span>
    </span>
  )
}
