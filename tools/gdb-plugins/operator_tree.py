import re

import gdb


def _logical_operator_type():
    '''Returns the LogicalOperator gdb.Type'''
    # This is a function, because the type may appear during gdb runtime.
    # Therefore, we cannot assign it on import.
    return gdb.lookup_type('memgraph::query::plan::LogicalOperator')


def _iter_fields_and_base_classes(value):
    '''Iterate all fields of value.type'''
    types_to_process = [value.type]
    while types_to_process:
        for field in types_to_process.pop().fields():
            if field.is_base_class:
                types_to_process.append(field.type)
            yield field


def _fields(value):
    '''Return a list of value.type fields.'''
    return [f for f in _iter_fields_and_base_classes(value)
            if not f.is_base_class]


def _has_field(value, field_name):
    '''Return True if value.type has a field named field_name.'''
    return field_name in [f.name for f in _fields(value)]


def _base_classes(value):
    '''Return a list of base classes for value.type.'''
    return [f for f in _iter_fields_and_base_classes(value)
            if f.is_base_class]


def _is_instance(value, type_):
    '''Return True if value is an instance of type.'''
    return value.type.unqualified() == type_ or \
            type_ in [base.type for base in _base_classes(value)]


# Pattern for matching std::unique_ptr<T, Deleter> and std::shared_ptr<T>
_SMART_PTR_TYPE_PATTERN = \
        re.compile(r'^std::(unique|shared)_ptr<(?P<pointee_type>[\w:]*)')


def _is_smart_ptr_type(type_, type_name=None):
    unqualified = type_.strip_typedefs().unqualified() if hasattr(type_, 'strip_typedefs') else type_.unqualified()
    if unqualified.name is None:
        return False
    match = _SMART_PTR_TYPE_PATTERN.match(unqualified.name)
    if match is None or type_name is None:
        return bool(match)
    return type_name == match.group('pointee_type')


def _is_smart_ptr(maybe_smart_ptr, type_name=None):
    return _is_smart_ptr_type(maybe_smart_ptr.type, type_name)


def _smart_ptr_pointee(smart_ptr):
    '''Returns the pointer to object in shared_ptr/unique_ptr.'''
    # This function may not be needed when gdb adds dereferencing
    # shared_ptr/unique_ptr via Python API.
    if _has_field(smart_ptr, '_M_ptr'):
        # shared_ptr
        return smart_ptr['_M_ptr']
    if _has_field(smart_ptr, '_M_t'):
        # unique_ptr
        smart_ptr = smart_ptr['_M_t']
        if _has_field(smart_ptr, '_M_t'):
            # Check for one more level of _M_t
            smart_ptr = smart_ptr['_M_t']
        if _has_field(smart_ptr, '_M_head_impl'):
            return smart_ptr['_M_head_impl']


def _deref_smart_ptr(smart_ptr):
    '''Dereference a smart pointer to a LogicalOperator, or return None if null.'''
    pointee = _smart_ptr_pointee(smart_ptr)
    if pointee is None or int(pointee) == 0:
        return None
    op = pointee.dereference()
    return op.cast(op.dynamic_type)


def _get_operator_input(operator):
    '''Returns the input operator of given operator, if it has any.'''
    if not _has_field(operator, 'input_'):
        return None
    return _deref_smart_ptr(operator['input_'])


def _get_operator_inputs(operator):
    '''Returns (field_name, child_operator) pairs for all non-null child operators.'''
    inputs = []
    seen_fields = set()
    for field in _fields(operator):
        if not field.name or field.name in seen_fields:
            continue
        seen_fields.add(field.name)
        if not hasattr(field, 'bitpos'):
            continue
        if field.type is not None and not _is_smart_ptr_type(field.type, 'memgraph::query::plan::LogicalOperator'):
            continue
        field_val = operator[field.name]
        if not _is_smart_ptr(field_val, 'memgraph::query::plan::LogicalOperator'):
            continue
        child_op = _deref_smart_ptr(field_val)
        if child_op is not None:
            inputs.append((field.name, child_op))
    return inputs


def _format_operator_tree(root_op):
    '''Format the logical operator tree into lines, including binary and multi-branch operators.'''
    lines = []

    def visit(op, indent, label, ancestors):
        prefix = '  ' * indent
        addr = int(op.address) if op.address is not None else None
        node_desc = '%s <%s>' % (op.type.name, op.address)
        if label:
            header = '%s* [%s] %s' % (prefix, label, node_desc)
        else:
            header = '%s* %s' % (prefix, node_desc)
        if addr is not None and addr in ancestors:
            lines.append('%s (cycle)' % header)
            return
        lines.append(header)
        next_ancestors = ancestors | ({addr} if addr is not None else set())
        children = _get_operator_inputs(op)
        if len(children) == 1 and children[0][0] == 'input_':
            visit(children[0][1], indent, None, next_ancestors)
        else:
            for field_name, child_op in children:
                visit(child_op, indent + 1, field_name, next_ancestors)

    visit(root_op, 0, None, set())
    return lines


class PrintOperatorTree(gdb.Command):
    '''Print the tree of logical operators from the expression.'''
    def __init__(self):
        super(PrintOperatorTree, self).__init__("print-operator-tree",
                                                gdb.COMMAND_USER,
                                                gdb.COMPLETE_EXPRESSION)

    def invoke(self, argument, from_tty):
        try:
            operator = gdb.parse_and_eval(argument)
        except gdb.error as e:
            raise gdb.GdbError(*e.args)
        logical_operator_type = _logical_operator_type()
        if operator.type.code == gdb.TYPE_CODE_PTR and int(operator) == 0:
            raise gdb.GdbError("Cannot print operator tree for null pointer")
        if operator.type.code in (gdb.TYPE_CODE_PTR, gdb.TYPE_CODE_REF):
            operator = operator.referenced_value()
        if _is_smart_ptr(operator, 'memgraph::query::plan::LogicalOperator'):
            pointee = _smart_ptr_pointee(operator)
            if pointee is None or int(pointee) == 0:
                raise gdb.GdbError("Cannot print operator tree for empty smart pointer")
            operator = pointee.dereference()
        if not _is_instance(operator, logical_operator_type):
            raise gdb.GdbError("Expected a '%s', but got '%s'" %
                               (logical_operator_type, operator.type))
        root_op = operator.cast(operator.dynamic_type)
        print('\n'.join(_format_operator_tree(root_op)))


PrintOperatorTree()
