import { executionRecoveryZh } from './executionRecovery'
import core from './zh-CN/core'
import workbench from './zh-CN/workbench'
import cases from './zh-CN/cases'
import execution from './zh-CN/execution'
import devices from './zh-CN/devices'
import system from './zh-CN/system'

export default {
  executionRecovery: executionRecoveryZh,
  ...core,
  ...workbench,
  ...cases,
  ...execution,
  ...devices,
  ...system,
}
