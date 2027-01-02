import { executionRecoveryEn } from './executionRecovery'
import core from './en-US/core'
import workbench from './en-US/workbench'
import cases from './en-US/cases'
import execution from './en-US/execution'
import devices from './en-US/devices'
import system from './en-US/system'

export default {
  executionRecovery: executionRecoveryEn,
  ...core,
  ...workbench,
  ...cases,
  ...execution,
  ...devices,
  ...system,
}
