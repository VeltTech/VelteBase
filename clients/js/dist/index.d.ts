/** A Node Buffer is a Uint8Array, which is all that an upload needs of it. */
type Buffer = Uint8Array;
declare namespace NodeJS {
	/** A stream of a file being read, as Node's fs.createReadStream returns. */
	interface ReadableStream {
		readable: boolean;
		read(size?: number): unknown;
	}
}
type Fetch = typeof fetch;
interface FunctionsResponseSuccess<T> {
	data: T;
	error: null;
	response?: Response;
}
interface FunctionsResponseFailure {
	data: null;
	error: any;
	response?: Response;
}
type FunctionsResponse<T> = FunctionsResponseSuccess<T> | FunctionsResponseFailure;
/**
 * Base error for Velte Edge Function invocations.
 *
 * @example
 * ```ts
 * import { FunctionsError } from 'velte-client'
 *
 * throw new FunctionsError('Unexpected error invoking function', 'FunctionsError', {
 *   requestId: 'abc123',
 * })
 * ```
 */
export declare class FunctionsError extends Error {
	context: any;
	constructor(message: string, name?: string, context?: any);
}
/**
 * Error thrown when the network request to an Edge Function fails.
 *
 * @example
 * ```ts
 * import { FunctionsFetchError } from 'velte-client'
 *
 * throw new FunctionsFetchError({ requestId: 'abc123' })
 * ```
 */
export declare class FunctionsFetchError extends FunctionsError {
	constructor(context: any);
}
/**
 * Error thrown when the Velte relay cannot reach the Edge Function.
 *
 * @example
 * ```ts
 * import { FunctionsRelayError } from 'velte-client'
 *
 * throw new FunctionsRelayError({ region: 'us-east-1' })
 * ```
 */
export declare class FunctionsRelayError extends FunctionsError {
	constructor(context: any);
}
/**
 * Error thrown when the Edge Function returns a non-2xx status code.
 *
 * @example
 * ```ts
 * import { FunctionsHttpError } from 'velte-client'
 *
 * throw new FunctionsHttpError({ status: 500 })
 * ```
 */
export declare class FunctionsHttpError extends FunctionsError {
	constructor(context: any);
}
export declare enum FunctionRegion {
	Any = "any",
	ApNortheast1 = "ap-northeast-1",
	ApNortheast2 = "ap-northeast-2",
	ApSouth1 = "ap-south-1",
	ApSoutheast1 = "ap-southeast-1",
	ApSoutheast2 = "ap-southeast-2",
	CaCentral1 = "ca-central-1",
	EuCentral1 = "eu-central-1",
	EuWest1 = "eu-west-1",
	EuWest2 = "eu-west-2",
	EuWest3 = "eu-west-3",
	SaEast1 = "sa-east-1",
	UsEast1 = "us-east-1",
	UsWest1 = "us-west-1",
	UsWest2 = "us-west-2"
}
export type FunctionInvokeOptions = {
	/**
	 * Object representing the headers to send with the request.
	 */
	headers?: {
		[key: string]: string;
	};
	/**
	 * The HTTP verb of the request
	 */
	method?: "POST" | "GET" | "PUT" | "PATCH" | "DELETE";
	/**
	 * The Region to invoke the function in.
	 */
	region?: FunctionRegion;
	/**
	 * The body of the request.
	 */
	body?: File | Blob | ArrayBuffer | FormData | ReadableStream<Uint8Array> | Record<string, any> | string;
	/**
	 * The AbortSignal to use for the request.
	 * */
	signal?: AbortSignal;
	/**
	 * The timeout for the request in milliseconds.
	 * If the function takes longer than this, the request will be aborted.
	 * */
	timeout?: number;
};
declare class FunctionsClient {
	protected url: string;
	protected headers: Record<string, string>;
	protected region: FunctionRegion;
	protected fetch: Fetch;
	/**
	 * Creates a new Functions client bound to an Edge Functions URL.
	 *
	 * @example
	 * ```ts
	 * import { FunctionsClient, FunctionRegion } from 'velte-client'
	 *
	 * const functions = new FunctionsClient('http://127.0.0.1:24000/functions/v1', {
	 *   headers: { apikey: 'public-anon-key' },
	 *   region: FunctionRegion.UsEast1,
	 * })
	 * ```
	 */
	constructor(url: string, { headers, customFetch, region, }?: {
		headers?: Record<string, string>;
		customFetch?: Fetch;
		region?: FunctionRegion;
	});
	/**
	 * Updates the authorization header
	 * @param token - the new jwt token sent in the authorisation header
	 * @example
	 * ```ts
	 * functions.setAuth(session.access_token)
	 * ```
	 */
	setAuth(token: string): void;
	/**
	 * Invokes a function
	 * @param functionName - The name of the Function to invoke.
	 * @param options - Options for invoking the Function.
	 * @example
	 * ```ts
	 * const { data, error } = await functions.invoke('hello-world', {
	 *   body: { name: 'Ada' },
	 * })
	 * ```
	 */
	invoke<T = any>(functionName: string, options?: FunctionInvokeOptions): Promise<FunctionsResponse<T>>;
}
//#region src/PostgrestError.d.ts
/**
 * Error format
 *
 * {@link https://postgrest.org/en/stable/api.html?highlight=options#errors-and-http-status-codes}
 */
export declare class PostgrestError extends Error {
	details: string;
	hint: string;
	code: string;
	/**
	 * @example
	 * ```ts
	 * import PostgrestError from 'velte-client'
	 *
	 * throw new PostgrestError({
	 *   message: 'Row level security prevented the request',
	 *   details: 'RLS denied the insert',
	 *   hint: 'Check your policies',
	 *   code: 'PGRST301',
	 * })
	 * ```
	 */
	constructor(context: {
		message: string;
		details: string;
		hint: string;
		code: string;
	});
}
type Fetch$1 = typeof fetch;
type GenericRelationship = {
	foreignKeyName: string;
	columns: string[];
	isOneToOne?: boolean;
	referencedRelation: string;
	referencedColumns: string[];
};
type GenericTable = {
	Row: Record<string, unknown>;
	Insert: Record<string, unknown>;
	Update: Record<string, unknown>;
	Relationships: GenericRelationship[];
};
type GenericUpdatableView = {
	Row: Record<string, unknown>;
	Insert: Record<string, unknown>;
	Update: Record<string, unknown>;
	Relationships: GenericRelationship[];
};
type GenericNonUpdatableView = {
	Row: Record<string, unknown>;
	Relationships: GenericRelationship[];
};
type GenericView = GenericUpdatableView | GenericNonUpdatableView;
type GenericSetofOption = {
	isSetofReturn?: boolean | undefined;
	isOneToOne?: boolean | undefined;
	isNotNullable?: boolean | undefined;
	to: string;
	from: string;
};
type GenericFunction = {
	Args: Record<string, unknown> | never;
	Returns: unknown;
	SetofOptions?: GenericSetofOption;
};
type GenericSchema = {
	Tables: Record<string, GenericTable>;
	Views: Record<string, GenericView>;
	Functions: Record<string, GenericFunction>;
};
type ClientServerOptions = {
	PostgrestVersion?: string;
};
type AggregateWithoutColumnFunctions = "count";
type AggregateWithColumnFunctions = "sum" | "avg" | "min" | "max" | AggregateWithoutColumnFunctions;
type AggregateFunctions = AggregateWithColumnFunctions;
type Json = string | number | boolean | null | {
	[key: string]: Json | undefined;
} | Json[];
type PostgresSQLNumberTypes = "int2" | "int4" | "int8" | "float4" | "float8" | "numeric";
type PostgresSQLStringTypes = "bytea" | "bpchar" | "varchar" | "date" | "text" | "citext" | "time" | "timetz" | "timestamp" | "timestamptz" | "uuid" | "vector";
type SingleValuePostgreSQLTypes = PostgresSQLNumberTypes | PostgresSQLStringTypes | "bool" | "json" | "jsonb" | "void" | "record" | string;
type ArrayPostgreSQLTypes = `_${SingleValuePostgreSQLTypes}`;
type TypeScriptSingleValueTypes<T extends SingleValuePostgreSQLTypes> = T extends "bool" ? boolean : T extends PostgresSQLNumberTypes ? number : T extends PostgresSQLStringTypes ? string : T extends "json" | "jsonb" ? Json : T extends "void" ? undefined : T extends "record" ? Record<string, unknown> : unknown;
type StripUnderscore<T extends string> = T extends `_${infer U}` ? U : T;
type PostgreSQLTypes = SingleValuePostgreSQLTypes | ArrayPostgreSQLTypes;
type TypeScriptTypes<T extends PostgreSQLTypes> = T extends ArrayPostgreSQLTypes ? TypeScriptSingleValueTypes<StripUnderscore<Extract<T, SingleValuePostgreSQLTypes>>>[] : TypeScriptSingleValueTypes<T>;
type UnionToIntersection$1<U> = (U extends any ? (k: U) => void : never) extends ((k: infer I) => void) ? I : never;
type LastOf$1<T> = UnionToIntersection$1<T extends any ? () => T : never> extends (() => infer R) ? R : never;
type Push<T extends any[], V> = [
	...T,
	V
];
type UnionToTuple<T, L$1 = LastOf$1<T>, N = ([
	T
] extends [
	never
] ? true : false)> = N extends true ? [
] : Push<UnionToTuple<Exclude<T, L$1>>, L$1>;
type UnionToArray<T> = UnionToTuple<T>;
type ExtractFirstProperty<T> = T extends {
	[K in keyof T]: infer U;
} ? U : never;
type ContainsNull<T> = null extends T ? true : false;
type IsNonEmptyArray<T> = Exclude<T, undefined> extends readonly [
	unknown,
	...unknown[]
] ? true : false;
type TablesAndViews$2<Schema extends GenericSchema> = Schema["Tables"] & Exclude<Schema["Views"], "">;
type ParseQuery<Query extends string> = string extends Query ? GenericStringError : ParseNodes<EatWhitespace<Query>> extends [
	infer Nodes,
	`${infer Remainder}`
] ? Nodes extends Ast.Node[] ? EatWhitespace<Remainder> extends "" ? SimplifyDeep<Nodes> : ParserError<`Unexpected input: ${Remainder}`> : ParserError<"Invalid nodes array structure"> : ParseNodes<EatWhitespace<Query>>;
type ParseNodes<Input extends string> = string extends Input ? GenericStringError : ParseNodesHelper<Input, [
]>;
type ParseNodesHelper<Input extends string, Nodes$1 extends Ast.Node[]> = ParseNode<Input> extends [
	infer Node,
	`${infer Remainder}`
] ? Node extends Ast.Node ? EatWhitespace<Remainder> extends `,${infer Remainder}` ? ParseNodesHelper<EatWhitespace<Remainder>, [
	...Nodes$1,
	Node
]> : [
	[
		...Nodes$1,
		Node
	],
	EatWhitespace<Remainder>
] : ParserError<"Invalid node type in nodes helper"> : ParseNode<Input>;
type ParseNode<Input extends string> = Input extends "" ? ParserError<"Empty string"> : Input extends `*${infer Remainder}` ? [
	Ast.StarNode,
	EatWhitespace<Remainder>
] : Input extends `...${infer Remainder}` ? ParseField<EatWhitespace<Remainder>> extends [
	infer TargetField,
	`${infer Remainder}`
] ? TargetField extends Ast.FieldNode ? [
	{
		type: "spread";
		target: TargetField;
	},
	EatWhitespace<Remainder>
] : ParserError<"Invalid target field type in spread"> : ParserError<`Unable to parse spread resource at \`${Input}\``> : ParseIdentifier<Input> extends [
	infer NameOrAlias,
	`${infer Remainder}`
] ? EatWhitespace<Remainder> extends `::${infer _}` ? ParseField<Input> : EatWhitespace<Remainder> extends `:${infer Remainder}` ? ParseField<EatWhitespace<Remainder>> extends [
	infer Field,
	`${infer Remainder}`
] ? Field extends Ast.FieldNode ? [
	Omit<Field, "alias"> & {
		alias: NameOrAlias;
	},
	EatWhitespace<Remainder>
] : ParserError<"Invalid field type in alias parsing"> : ParserError<`Unable to parse renamed field at \`${Input}\``> : ParseField<Input> : ParserError<`Expected identifier at \`${Input}\``>;
type ParseField<Input extends string> = Input extends "" ? ParserError<"Empty string"> : ParseIdentifier<Input> extends [
	infer Name,
	`${infer Remainder}`
] ? Name extends "count" ? ParseCountField<Input> : Remainder extends `!inner${infer Remainder}` ? ParseEmbeddedResource<EatWhitespace<Remainder>> extends [
	infer Children,
	`${infer Remainder}`
] ? Children extends Ast.Node[] ? [
	{
		type: "field";
		name: Name;
		innerJoin: true;
		children: Children;
	},
	Remainder
] : ParserError<"Invalid children array in inner join"> : CreateParserErrorIfRequired<ParseEmbeddedResource<EatWhitespace<Remainder>>, `Expected embedded resource after "!inner" at \`${Remainder}\``> : EatWhitespace<Remainder> extends `!left${infer Remainder}` ? ParseEmbeddedResource<EatWhitespace<Remainder>> extends [
	infer Children,
	`${infer Remainder}`
] ? Children extends Ast.Node[] ? [
	{
		type: "field";
		name: Name;
		children: Children;
	},
	EatWhitespace<Remainder>
] : ParserError<"Invalid children array in left join"> : CreateParserErrorIfRequired<ParseEmbeddedResource<EatWhitespace<Remainder>>, `Expected embedded resource after "!left" at \`${EatWhitespace<Remainder>}\``> : EatWhitespace<Remainder> extends `!${infer Remainder}` ? ParseIdentifier<EatWhitespace<Remainder>> extends [
	infer Hint,
	`${infer Remainder}`
] ? EatWhitespace<Remainder> extends `!inner${infer Remainder}` ? ParseEmbeddedResource<EatWhitespace<Remainder>> extends [
	infer Children,
	`${infer Remainder}`
] ? Children extends Ast.Node[] ? [
	{
		type: "field";
		name: Name;
		hint: Hint;
		innerJoin: true;
		children: Children;
	},
	EatWhitespace<Remainder>
] : ParserError<"Invalid children array in hint inner join"> : ParseEmbeddedResource<EatWhitespace<Remainder>> : ParseEmbeddedResource<EatWhitespace<Remainder>> extends [
	infer Children,
	`${infer Remainder}`
] ? Children extends Ast.Node[] ? [
	{
		type: "field";
		name: Name;
		hint: Hint;
		children: Children;
	},
	EatWhitespace<Remainder>
] : ParserError<"Invalid children array in hint"> : ParseEmbeddedResource<EatWhitespace<Remainder>> : ParserError<`Expected identifier after "!" at \`${EatWhitespace<Remainder>}\``> : EatWhitespace<Remainder> extends `(${infer _}` ? ParseEmbeddedResource<EatWhitespace<Remainder>> extends [
	infer Children,
	`${infer Remainder}`
] ? Children extends Ast.Node[] ? [
	{
		type: "field";
		name: Name;
		children: Children;
	},
	EatWhitespace<Remainder>
] : ParserError<"Invalid children array in field"> : ParseEmbeddedResource<EatWhitespace<Remainder>> : ParseNonEmbeddedResourceField<Input> : ParserError<`Expected identifier at \`${Input}\``>;
type ParseCountField<Input extends string> = ParseIdentifier<Input> extends [
	"count",
	`${infer Remainder}`
] ? (EatWhitespace<Remainder> extends `()${infer Remainder_}` ? EatWhitespace<Remainder_> : EatWhitespace<Remainder>) extends `${infer Remainder}` ? Remainder extends `::${infer _}` ? ParseFieldTypeCast<Remainder> extends [
	infer CastType,
	`${infer Remainder}`
] ? [
	{
		type: "field";
		name: "count";
		aggregateFunction: "count";
		castType: CastType;
	},
	Remainder
] : ParseFieldTypeCast<Remainder> : [
	{
		type: "field";
		name: "count";
		aggregateFunction: "count";
	},
	Remainder
] : never : ParserError<`Expected "count" at \`${Input}\``>;
type ParseEmbeddedResource<Input extends string> = Input extends `(${infer Remainder}` ? EatWhitespace<Remainder> extends `)${infer Remainder}` ? [
	[
	],
	EatWhitespace<Remainder>
] : ParseNodes<EatWhitespace<Remainder>> extends [
	infer Nodes,
	`${infer Remainder}`
] ? Nodes extends Ast.Node[] ? EatWhitespace<Remainder> extends `)${infer Remainder}` ? [
	Nodes,
	EatWhitespace<Remainder>
] : ParserError<`Expected ")" at \`${EatWhitespace<Remainder>}\``> : ParserError<"Invalid nodes array in embedded resource"> : ParseNodes<EatWhitespace<Remainder>> : ParserError<`Expected "(" at \`${Input}\``>;
type ParseNonEmbeddedResourceField<Input extends string> = ParseIdentifier<Input> extends [
	infer Name,
	`${infer Remainder}`
] ? (Remainder extends `->${infer PathAndRest}` ? ParseJsonAccessor<Remainder> extends [
	infer PropertyName,
	infer PropertyType,
	`${infer Remainder}`
] ? [
	{
		type: "field";
		name: Name;
		alias: PropertyName;
		castType: PropertyType;
		jsonPath: JsonPathToAccessor<PathAndRest extends `${infer Path},${string}` ? Path : PathAndRest>;
	},
	Remainder
] : ParseJsonAccessor<Remainder> : [
	{
		type: "field";
		name: Name;
	},
	Remainder
]) extends infer Parsed ? Parsed extends [
	infer Field,
	`${infer Remainder}`
] ? (Remainder extends `::${infer _}` ? ParseFieldTypeCast<Remainder> extends [
	infer CastType,
	`${infer Remainder}`
] ? [
	Omit<Field, "castType"> & {
		castType: CastType;
	},
	Remainder
] : ParseFieldTypeCast<Remainder> : [
	Field,
	Remainder
]) extends infer Parsed ? Parsed extends [
	infer Field,
	`${infer Remainder}`
] ? Remainder extends `.${infer _}` ? ParseFieldAggregation<Remainder> extends [
	infer AggregateFunction,
	`${infer Remainder}`
] ? Remainder extends `::${infer _}` ? ParseFieldTypeCast<Remainder> extends [
	infer CastType,
	`${infer Remainder}`
] ? [
	Omit<Field, "castType"> & {
		aggregateFunction: AggregateFunction;
		castType: CastType;
	},
	Remainder
] : ParseFieldTypeCast<Remainder> : [
	Field & {
		aggregateFunction: AggregateFunction;
	},
	Remainder
] : ParseFieldAggregation<Remainder> : [
	Field,
	Remainder
] : Parsed : never : Parsed : never : ParserError<`Expected identifier at \`${Input}\``>;
type ParseJsonAccessor<Input extends string> = Input extends `->${infer Remainder}` ? Remainder extends `>${infer Remainder}` ? ParseIdentifier<Remainder> extends [
	infer Name,
	`${infer Remainder}`
] ? [
	Name,
	"text",
	EatWhitespace<Remainder>
] : ParserError<"Expected property name after `->>`"> : ParseIdentifier<Remainder> extends [
	infer Name,
	`${infer Remainder}`
] ? ParseJsonAccessor<Remainder> extends [
	infer PropertyName,
	infer PropertyType,
	`${infer Remainder}`
] ? [
	PropertyName,
	PropertyType,
	EatWhitespace<Remainder>
] : [
	Name,
	"json",
	EatWhitespace<Remainder>
] : ParserError<"Expected property name after `->`"> : ParserError<"Expected ->">;
type ParseFieldTypeCast<Input extends string> = EatWhitespace<Input> extends `::${infer Remainder}` ? ParseIdentifier<EatWhitespace<Remainder>> extends [
	`${infer CastType}`,
	`${infer Remainder}`
] ? [
	CastType,
	EatWhitespace<Remainder>
] : ParserError<`Invalid type for \`::\` operator at \`${Remainder}\``> : ParserError<"Expected ::">;
type ParseFieldAggregation<Input extends string> = EatWhitespace<Input> extends `.${infer Remainder}` ? ParseIdentifier<EatWhitespace<Remainder>> extends [
	`${infer FunctionName}`,
	`${infer Remainder}`
] ? FunctionName extends Token.AggregateFunction ? EatWhitespace<Remainder> extends `()${infer Remainder}` ? [
	FunctionName,
	EatWhitespace<Remainder>
] : ParserError<`Expected \`()\` after \`.\` operator \`${FunctionName}\``> : ParserError<`Invalid type for \`.\` operator \`${FunctionName}\``> : ParserError<`Invalid type for \`.\` operator at \`${Remainder}\``> : ParserError<"Expected .">;
type ParseIdentifier<Input extends string> = ParseLetters<Input> extends [
	infer Name,
	`${infer Remainder}`
] ? [
	Name,
	EatWhitespace<Remainder>
] : ParseQuotedLetters<Input> extends [
	infer Name,
	`${infer Remainder}`
] ? [
	Name,
	EatWhitespace<Remainder>
] : ParserError<`No (possibly double-quoted) identifier at \`${Input}\``>;
type ParseLetters<Input extends string> = string extends Input ? GenericStringError : ParseLettersHelper<Input, ""> extends [
	`${infer Letters}`,
	`${infer Remainder}`
] ? Letters extends "" ? ParserError<`Expected letter at \`${Input}\``> : [
	Letters,
	Remainder
] : ParseLettersHelper<Input, "">;
type ParseLettersHelper<Input extends string, Acc extends string> = string extends Input ? GenericStringError : Input extends `${infer L}${infer Remainder}` ? L extends Token.Letter ? ParseLettersHelper<Remainder, `${Acc}${L}`> : [
	Acc,
	Input
] : [
	Acc,
	""
];
type ParseQuotedLetters<Input extends string> = string extends Input ? GenericStringError : Input extends `"${infer Remainder}` ? ParseQuotedLettersHelper<Remainder, ""> extends [
	`${infer Letters}`,
	`${infer Remainder}`
] ? Letters extends "" ? ParserError<`Expected string at \`${Remainder}\``> : [
	Letters,
	Remainder
] : ParseQuotedLettersHelper<Remainder, ""> : ParserError<`Not a double-quoted string at \`${Input}\``>;
type ParseQuotedLettersHelper<Input extends string, Acc extends string> = string extends Input ? GenericStringError : Input extends `${infer L}${infer Remainder}` ? L extends "\"" ? [
	Acc,
	Remainder
] : ParseQuotedLettersHelper<Remainder, `${Acc}${L}`> : ParserError<`Missing closing double-quote in \`"${Acc}${Input}\``>;
type EatWhitespace<Input extends string> = string extends Input ? GenericStringError : Input extends `${Token.Whitespace}${infer Remainder}` ? EatWhitespace<Remainder> : Input;
type CreateParserErrorIfRequired<Input, Message extends string> = Input extends ParserError<string> ? Input : ParserError<Message>;
type ParserError<Message extends string> = {
	error: true;
} & Message;
type GenericStringError = ParserError<"Received a generic string">;
declare namespace Ast {
	type Node = FieldNode | StarNode | SpreadNode;
	type FieldNode = {
		type: "field";
		name: string;
		alias?: string;
		hint?: string;
		innerJoin?: true;
		castType?: string;
		jsonPath?: string;
		aggregateFunction?: Token.AggregateFunction;
		children?: Node[];
	};
	type StarNode = {
		type: "star";
	};
	type SpreadNode = {
		type: "spread";
		target: FieldNode & {
			children: Node[];
		};
	};
}
declare namespace Token {
	export type Whitespace = " " | "\n" | "\t";
	type LowerAlphabet = "a" | "b" | "c" | "d" | "e" | "f" | "g" | "h" | "i" | "j" | "k" | "l" | "m" | "n" | "o" | "p" | "q" | "r" | "s" | "t" | "u" | "v" | "w" | "x" | "y" | "z";
	type Alphabet = LowerAlphabet | Uppercase<LowerAlphabet>;
	type Digit = "1" | "2" | "3" | "4" | "5" | "6" | "7" | "8" | "9" | "0";
	export type Letter = Alphabet | Digit | "_";
	export type AggregateFunction = "count" | "sum" | "avg" | "min" | "max";
	export {};
}
type IsAny$1<T> = 0 extends 1 & T ? true : false;
type SelectQueryError<Message extends string> = {
	error: true;
} & Message;
type DeduplicateRelationships<T extends readonly unknown[]> = T extends readonly [
	infer First,
	...infer Rest
] ? First extends Rest[number] ? DeduplicateRelationships<Rest extends readonly unknown[] ? Rest : [
]> : [
	First,
	...DeduplicateRelationships<Rest extends readonly unknown[] ? Rest : [
	]>
] : T;
type GetFieldNodeResultName<Field$1 extends Ast.FieldNode> = Field$1["alias"] extends string ? Field$1["alias"] : Field$1["aggregateFunction"] extends AggregateFunctions ? Field$1["aggregateFunction"] : Field$1["name"];
type FilterRelationNodes<Nodes$1 extends Ast.Node[]> = UnionToArray<{
	[K in keyof Nodes$1]: Nodes$1[K] extends Ast.SpreadNode ? Nodes$1[K]["target"] : Nodes$1[K] extends Ast.FieldNode ? IsNonEmptyArray<Nodes$1[K]["children"]> extends true ? Nodes$1[K] : never : never;
}[number]>;
type ResolveRelationships<Schema extends GenericSchema, RelationName extends string, Relationships extends GenericRelationship[], Nodes$1 extends Ast.FieldNode[]> = UnionToArray<{
	[K in keyof Nodes$1]: Nodes$1[K] extends Ast.FieldNode ? ResolveRelationship<Schema, Relationships, Nodes$1[K], RelationName> extends infer Relation ? Relation extends {
		relation: {
			referencedRelation: string;
			foreignKeyName: string;
			match: string;
		};
		from: string;
	} ? {
		referencedTable: Relation["relation"]["referencedRelation"];
		fkName: Relation["relation"]["foreignKeyName"];
		from: Relation["from"];
		match: Relation["relation"]["match"];
		fieldName: GetFieldNodeResultName<Nodes$1[K]>;
	} : Relation : never : never;
}>[0];
type IsDoubleReference<T, U> = T extends {
	referencedTable: infer RT;
	fieldName: infer FN;
	match: infer M;
} ? M extends "col" | "refrel" ? U extends {
	referencedTable: RT;
	fieldName: FN;
	match: M;
} ? true : false : false : false;
type CheckDuplicates<Arr extends any[], Current> = Arr extends [
	infer Head,
	...infer Tail
] ? IsDoubleReference<Current, Head> extends true ? Head | CheckDuplicates<Tail, Current> : CheckDuplicates<Tail, Current> : never;
type FindDuplicatesWithinDeduplicated<Arr extends any[]> = Arr extends [
	infer Head,
	...infer Tail
] ? CheckDuplicates<Tail, Head> | FindDuplicatesWithinDeduplicated<Tail> : never;
type FindDuplicates<Arr extends any[]> = FindDuplicatesWithinDeduplicated<DeduplicateRelationships<Arr>>;
type CheckDuplicateEmbededReference<Schema extends GenericSchema, RelationName extends string, Relationships extends GenericRelationship[], Nodes$1 extends Ast.Node[]> = FilterRelationNodes<Nodes$1> extends infer RelationsNodes ? RelationsNodes extends Ast.FieldNode[] ? ResolveRelationships<Schema, RelationName, Relationships, RelationsNodes> extends infer ResolvedRels ? ResolvedRels extends unknown[] ? FindDuplicates<ResolvedRels> extends infer Duplicates ? Duplicates extends never ? false : Duplicates extends {
	fieldName: infer FieldName;
} ? FieldName extends string ? {
	[K in FieldName]: SelectQueryError<`table "${RelationName}" specified more than once use hinting for desambiguation`>;
} : false : false : false : false : false : false : false;
type HasFKeyToFRel<FRelName, Relationships> = Relationships extends [
	infer R
] ? R extends {
	referencedRelation: FRelName;
} ? true : false : Relationships extends [
	infer R,
	...infer Rest
] ? HasFKeyToFRel<FRelName, [
	R
]> extends true ? true : HasFKeyToFRel<FRelName, Rest> : false;
type HasMultipleFKeysToFRelDeduplicated<FRelName, Relationships> = Relationships extends [
	infer R,
	...infer Rest
] ? R extends {
	referencedRelation: FRelName;
} ? HasFKeyToFRel<FRelName, Rest> extends true ? true : HasMultipleFKeysToFRelDeduplicated<FRelName, Rest> : HasMultipleFKeysToFRelDeduplicated<FRelName, Rest> : false;
type HasMultipleFKeysToFRel<FRelName, Relationships extends unknown[]> = HasMultipleFKeysToFRelDeduplicated<FRelName, DeduplicateRelationships<Relationships>>;
type CheckRelationshipError<Schema extends GenericSchema, Relationships extends GenericRelationship[], CurrentTableOrView extends keyof TablesAndViews$2<Schema> & string, FoundRelation$1> = FoundRelation$1 extends SelectQueryError<string> ? FoundRelation$1 : FoundRelation$1 extends {
	relation: {
		referencedRelation: infer RelatedRelationName;
		name: string;
	};
	direction: "reverse";
} ? RelatedRelationName extends string ? HasMultipleFKeysToFRel<RelatedRelationName, Relationships> extends true ? SelectQueryError<`Could not embed because more than one relationship was found for '${RelatedRelationName}' and '${CurrentTableOrView}' you need to hint the column with ${RelatedRelationName}!<columnName> ?`> : FoundRelation$1 : never : FoundRelation$1 extends {
	relation: {
		referencedRelation: infer RelatedRelationName;
		name: string;
	};
	direction: "forward";
	from: infer From;
} ? RelatedRelationName extends string ? From extends keyof TablesAndViews$2<Schema> & string ? HasMultipleFKeysToFRel<RelatedRelationName, TablesAndViews$2<Schema>[From]["Relationships"]> extends true ? SelectQueryError<`Could not embed because more than one relationship was found for '${From}' and '${RelatedRelationName}' you need to hint the column with ${From}!<columnName> ?`> : FoundRelation$1 : never : never : FoundRelation$1;
type ResolveRelationship<Schema extends GenericSchema, Relationships extends GenericRelationship[], Field$1 extends Ast.FieldNode, CurrentTableOrView extends keyof TablesAndViews$2<Schema> & string> = ResolveReverseRelationship<Schema, Relationships, Field$1, CurrentTableOrView> extends infer ReverseRelationship ? ReverseRelationship extends false ? CheckRelationshipError<Schema, Relationships, CurrentTableOrView, ResolveForwardRelationship<Schema, Field$1, CurrentTableOrView>> : CheckRelationshipError<Schema, Relationships, CurrentTableOrView, ReverseRelationship> : never;
type ResolveReverseRelationship<Schema extends GenericSchema, Relationships extends GenericRelationship[], Field$1 extends Ast.FieldNode, CurrentTableOrView extends keyof TablesAndViews$2<Schema> & string> = FindFieldMatchingRelationships<Schema, Relationships, Field$1> extends infer FoundRelation ? FoundRelation extends never ? false : FoundRelation extends {
	referencedRelation: infer RelatedRelationName;
} ? RelatedRelationName extends string ? RelatedRelationName extends keyof TablesAndViews$2<Schema> ? FoundRelation extends {
	hint: string;
} ? {
	referencedTable: TablesAndViews$2<Schema>[RelatedRelationName];
	relation: FoundRelation;
	direction: "reverse";
	from: CurrentTableOrView;
} : HasMultipleFKeysToFRel<RelatedRelationName, Relationships> extends true ? SelectQueryError<`Could not embed because more than one relationship was found for '${RelatedRelationName}' and '${CurrentTableOrView}' you need to hint the column with ${RelatedRelationName}!<columnName> ?`> : {
	referencedTable: TablesAndViews$2<Schema>[RelatedRelationName];
	relation: FoundRelation;
	direction: "reverse";
	from: CurrentTableOrView;
} : SelectQueryError<`Relation '${RelatedRelationName}' not found in schema.`> : false : false : false;
type FindMatchingTableRelationships<Schema extends GenericSchema, Relationships extends GenericRelationship[], value extends string> = Relationships extends [
	infer R,
	...infer Rest
] ? Rest extends GenericRelationship[] ? R extends {
	referencedRelation: infer ReferencedRelation;
} ? ReferencedRelation extends keyof Schema["Tables"] ? R extends {
	foreignKeyName: value;
} ? R & {
	match: "fkname";
} : R extends {
	referencedRelation: value;
} ? R & {
	match: "refrel";
} : R extends {
	columns: [
		value
	];
} ? R & {
	match: "col";
} : FindMatchingTableRelationships<Schema, Rest, value> : FindMatchingTableRelationships<Schema, Rest, value> : false : false : false;
type FindMatchingViewRelationships<Schema extends GenericSchema, Relationships extends GenericRelationship[], value extends string> = Relationships extends [
	infer R,
	...infer Rest
] ? Rest extends GenericRelationship[] ? R extends {
	referencedRelation: infer ReferencedRelation;
} ? ReferencedRelation extends keyof Schema["Views"] ? R extends {
	foreignKeyName: value;
} ? R & {
	match: "fkname";
} : R extends {
	referencedRelation: value;
} ? R & {
	match: "refrel";
} : R extends {
	columns: [
		value
	];
} ? R & {
	match: "col";
} : FindMatchingViewRelationships<Schema, Rest, value> : FindMatchingViewRelationships<Schema, Rest, value> : false : false : false;
type FindMatchingHintTableRelationships<Schema extends GenericSchema, Relationships extends GenericRelationship[], hint extends string, name extends string> = Relationships extends [
	infer R,
	...infer Rest
] ? Rest extends GenericRelationship[] ? R extends {
	referencedRelation: infer ReferencedRelation;
} ? ReferencedRelation extends name ? R extends {
	foreignKeyName: hint;
} ? R & {
	match: "fkname";
} : R extends {
	referencedRelation: hint;
} ? R & {
	match: "refrel";
} : R extends {
	columns: [
		hint
	];
} ? R & {
	match: "col";
} : FindMatchingHintTableRelationships<Schema, Rest, hint, name> : FindMatchingHintTableRelationships<Schema, Rest, hint, name> : false : false : false;
type FindMatchingHintViewRelationships<Schema extends GenericSchema, Relationships extends GenericRelationship[], hint extends string, name extends string> = Relationships extends [
	infer R,
	...infer Rest
] ? Rest extends GenericRelationship[] ? R extends {
	referencedRelation: infer ReferencedRelation;
} ? ReferencedRelation extends name ? R extends {
	foreignKeyName: hint;
} ? R & {
	match: "fkname";
} : R extends {
	referencedRelation: hint;
} ? R & {
	match: "refrel";
} : R extends {
	columns: [
		hint
	];
} ? R & {
	match: "col";
} : FindMatchingHintViewRelationships<Schema, Rest, hint, name> : FindMatchingHintViewRelationships<Schema, Rest, hint, name> : false : false : false;
type IsColumnsNullable<Table extends Pick<GenericTable, "Row">, Columns extends (keyof Table["Row"])[]> = Columns extends [
	infer Column,
	...infer Rest
] ? Column extends keyof Table["Row"] ? ContainsNull<Table["Row"][Column]> extends true ? true : IsColumnsNullable<Table, Rest extends (keyof Table["Row"])[] ? Rest : [
]> : false : false;
type IsRelationNullable<Table extends GenericTable, Relation$1 extends GenericRelationship> = IsColumnsNullable<Table, Relation$1["columns"]>;
type TableForwardRelationships<Schema extends GenericSchema, TName> = TName extends keyof TablesAndViews$2<Schema> ? UnionToArray<RecursivelyFindRelationships<Schema, TName, keyof TablesAndViews$2<Schema>>> extends infer R ? R extends (GenericRelationship & {
	from: keyof TablesAndViews$2<Schema>;
})[] ? R : [
] : [
] : [
];
type RecursivelyFindRelationships<Schema extends GenericSchema, TName, Keys extends keyof TablesAndViews$2<Schema>> = Keys extends infer K ? K extends keyof TablesAndViews$2<Schema> ? FilterRelationships<TablesAndViews$2<Schema>[K]["Relationships"], TName, K> extends never ? RecursivelyFindRelationships<Schema, TName, Exclude<Keys, K>> : FilterRelationships<TablesAndViews$2<Schema>[K]["Relationships"], TName, K> | RecursivelyFindRelationships<Schema, TName, Exclude<Keys, K>> : false : false;
type FilterRelationships<R$1, TName, From$1> = R$1 extends readonly (infer Rel)[] ? Rel extends {
	referencedRelation: TName;
} ? Rel & {
	from: From$1;
} : never : never;
type ResolveForwardRelationship<Schema extends GenericSchema, Field$1 extends Ast.FieldNode, CurrentTableOrView extends keyof TablesAndViews$2<Schema> & string> = FindFieldMatchingRelationships<Schema, TablesAndViews$2<Schema>[Field$1["name"]]["Relationships"], Ast.FieldNode & {
	name: CurrentTableOrView;
	hint: Field$1["hint"];
}> extends infer FoundByName ? FoundByName extends GenericRelationship ? {
	referencedTable: TablesAndViews$2<Schema>[Field$1["name"]];
	relation: FoundByName;
	direction: "forward";
	from: Field$1["name"];
	type: "found-by-name";
} : FindFieldMatchingRelationships<Schema, TableForwardRelationships<Schema, CurrentTableOrView>, Field$1> extends infer FoundByMatch ? FoundByMatch extends GenericRelationship & {
	from: keyof TablesAndViews$2<Schema>;
} ? {
	referencedTable: TablesAndViews$2<Schema>[FoundByMatch["from"]];
	relation: FoundByMatch;
	direction: "forward";
	from: CurrentTableOrView;
	type: "found-by-match";
} : FindJoinTableRelationship<Schema, CurrentTableOrView, Field$1["name"]> extends infer FoundByJoinTable ? FoundByJoinTable extends GenericRelationship ? {
	referencedTable: TablesAndViews$2<Schema>[FoundByJoinTable["referencedRelation"]];
	relation: FoundByJoinTable & {
		match: "refrel";
	};
	direction: "forward";
	from: CurrentTableOrView;
	type: "found-by-join-table";
} : ResolveEmbededFunctionJoinTableRelationship<Schema, CurrentTableOrView, Field$1["name"]> extends infer FoundEmbededFunctionJoinTableRelation ? FoundEmbededFunctionJoinTableRelation extends GenericSetofOption ? {
	referencedTable: TablesAndViews$2<Schema>[FoundEmbededFunctionJoinTableRelation["to"]];
	relation: {
		foreignKeyName: `${Field$1["name"]}_${CurrentTableOrView}_${FoundEmbededFunctionJoinTableRelation["to"]}_forward`;
		columns: [
		];
		isOneToOne: FoundEmbededFunctionJoinTableRelation["isOneToOne"] extends true ? true : false;
		referencedColumns: [
		];
		referencedRelation: FoundEmbededFunctionJoinTableRelation["to"];
	} & {
		match: "func";
		isNotNullable: FoundEmbededFunctionJoinTableRelation["isNotNullable"] extends true ? true : FoundEmbededFunctionJoinTableRelation["isSetofReturn"] extends true ? false : true;
		isSetofReturn: FoundEmbededFunctionJoinTableRelation["isSetofReturn"];
	};
	direction: "forward";
	from: CurrentTableOrView;
	type: "found-by-embeded-function";
} : SelectQueryError<`could not find the relation between ${CurrentTableOrView} and ${Field$1["name"]}`> : SelectQueryError<`could not find the relation between ${CurrentTableOrView} and ${Field$1["name"]}`> : SelectQueryError<`could not find the relation between ${CurrentTableOrView} and ${Field$1["name"]}`> : SelectQueryError<`could not find the relation between ${CurrentTableOrView} and ${Field$1["name"]}`> : SelectQueryError<`could not find the relation between ${CurrentTableOrView} and ${Field$1["name"]}`>;
type ResolveJoinTableRelationship<Schema extends GenericSchema, CurrentTableOrView extends keyof TablesAndViews$2<Schema> & string, FieldName$1 extends string> = {
	[TableName in keyof TablesAndViews$2<Schema>]: DeduplicateRelationships<TablesAndViews$2<Schema>[TableName]["Relationships"]> extends readonly (infer Rel)[] ? Rel extends {
		referencedRelation: CurrentTableOrView;
	} ? DeduplicateRelationships<TablesAndViews$2<Schema>[TableName]["Relationships"]> extends readonly (infer OtherRel)[] ? OtherRel extends {
		referencedRelation: FieldName$1;
	} ? OtherRel : never : never : never : never;
}[keyof TablesAndViews$2<Schema>];
type ResolveEmbededFunctionJoinTableRelationship<Schema extends GenericSchema, CurrentTableOrView extends keyof TablesAndViews$2<Schema> & string, FieldName$1 extends string> = FindMatchingFunctionBySetofFrom<Schema["Functions"][FieldName$1], CurrentTableOrView> extends infer Fn ? Fn extends GenericFunction ? Fn["SetofOptions"] : false : false;
type FindJoinTableRelationship<Schema extends GenericSchema, CurrentTableOrView extends keyof TablesAndViews$2<Schema> & string, FieldName$1 extends string> = ResolveJoinTableRelationship<Schema, CurrentTableOrView, FieldName$1> extends infer Result ? [
	Result
] extends [
	never
] ? false : Result : never;
type FindFieldMatchingRelationships<Schema extends GenericSchema, Relationships extends GenericRelationship[], Field$1 extends Ast.FieldNode> = Field$1 extends {
	hint: string;
} ? FindMatchingHintTableRelationships<Schema, Relationships, Field$1["hint"], Field$1["name"]> extends GenericRelationship ? FindMatchingHintTableRelationships<Schema, Relationships, Field$1["hint"], Field$1["name"]> & {
	branch: "found-in-table-via-hint";
	hint: Field$1["hint"];
} : FindMatchingHintViewRelationships<Schema, Relationships, Field$1["hint"], Field$1["name"]> extends GenericRelationship ? FindMatchingHintViewRelationships<Schema, Relationships, Field$1["hint"], Field$1["name"]> & {
	branch: "found-in-view-via-hint";
	hint: Field$1["hint"];
} : SelectQueryError<"Failed to find matching relation via hint"> : FindMatchingTableRelationships<Schema, Relationships, Field$1["name"]> extends GenericRelationship ? FindMatchingTableRelationships<Schema, Relationships, Field$1["name"]> & {
	branch: "found-in-table-via-name";
	name: Field$1["name"];
} : FindMatchingViewRelationships<Schema, Relationships, Field$1["name"]> extends GenericRelationship ? FindMatchingViewRelationships<Schema, Relationships, Field$1["name"]> & {
	branch: "found-in-view-via-name";
	name: Field$1["name"];
} : SelectQueryError<"Failed to find matching relation via name">;
type JsonPathToAccessor<Path extends string> = Path extends `${infer P1}->${infer P2}` ? P2 extends `>${infer Rest}` ? JsonPathToAccessor<`${P1}.${Rest}`> : P2 extends string ? JsonPathToAccessor<`${P1}.${P2}`> : Path : Path extends `>${infer Rest}` ? JsonPathToAccessor<Rest> : Path extends `${infer P1}::${infer _}` ? JsonPathToAccessor<P1> : Path extends `${infer P1}${")" | ","}${infer _}` ? P1 : Path;
type JsonPathToType<T, Path extends string> = Path extends "" ? T : ContainsNull<T> extends true ? JsonPathToType<Exclude<T, null>, Path> : Path extends `${infer Key}.${infer Rest}` ? Key extends keyof T ? JsonPathToType<T[Key], Rest> : never : Path extends keyof T ? T[Path] : never;
type IsStringUnion<T> = string extends T ? false : T extends string ? [
	T
] extends [
	never
] ? false : true : false;
type MatchingFunctionBySetofFrom<Fn$1 extends GenericFunction, TableName$1 extends string> = Fn$1["SetofOptions"] extends GenericSetofOption ? TableName$1 extends Fn$1["SetofOptions"]["from"] ? Fn$1 : never : false;
type FindMatchingFunctionBySetofFrom<FnUnion, TableName$1 extends string> = FnUnion extends infer Fn extends GenericFunction ? MatchingFunctionBySetofFrom<Fn, TableName$1> : false;
type ComputedField<Schema extends GenericSchema, RelationName extends keyof TablesAndViews$2<Schema>, FieldName$1 extends keyof TablesAndViews$2<Schema>[RelationName]["Row"]> = FieldName$1 extends keyof Schema["Functions"] ? Schema["Functions"][FieldName$1] extends {
	Args: {
		"": TablesAndViews$2<Schema>[RelationName]["Row"];
	};
	Returns: any;
} ? FieldName$1 : never : never;
type GetComputedFields<Schema extends GenericSchema, RelationName extends keyof TablesAndViews$2<Schema>> = {
	[K in keyof TablesAndViews$2<Schema>[RelationName]["Row"]]: ComputedField<Schema, RelationName, K>;
}[keyof TablesAndViews$2<Schema>[RelationName]["Row"]];
interface PostgrestResponseBase {
	status: number;
	statusText: string;
}
interface PostgrestResponseSuccess<T> extends PostgrestResponseBase {
	error: null;
	data: T;
	count: number | null;
}
interface PostgrestResponseFailure extends PostgrestResponseBase {
	error: PostgrestError;
	data: null;
	count: null;
}
export type PostgrestSingleResponse<T> = PostgrestResponseSuccess<T> | PostgrestResponseFailure;
export type PostgrestMaybeSingleResponse<T> = PostgrestSingleResponse<T | null>;
export type PostgrestResponse<T> = PostgrestSingleResponse<T[]>;
type Prettify<T> = {
	[K in keyof T]: T[K];
} & {};
type SimplifyDeep<Type, ExcludeType = never> = ConditionalSimplifyDeep<Type, ExcludeType | NonRecursiveType | Set<unknown> | Map<unknown, unknown>, object>;
type ConditionalSimplifyDeep<Type, ExcludeType = never, IncludeType = unknown> = Type extends ExcludeType ? Type : Type extends IncludeType ? {
	[TypeKey in keyof Type]: ConditionalSimplifyDeep<Type[TypeKey], ExcludeType, IncludeType>;
} : Type;
type NonRecursiveType = BuiltIns | Function | (new (...arguments_: any[]) => unknown);
type BuiltIns = Primitive | void | Date | RegExp;
type Primitive = null | undefined | string | number | boolean | symbol | bigint;
type IsValidResultOverride<Result$1, NewResult, ErrorResult, ErrorNewResult> = Result$1 extends any[] ? NewResult extends any[] ? true : ErrorResult : NewResult extends any[] ? ErrorNewResult : true;
type CheckMatchingArrayTypes<Result$1, NewResult> = Result$1 extends SelectQueryError<string> ? NewResult : IsValidResultOverride<Result$1, NewResult, {
	Error: "Type mismatch: Cannot cast array result to a single object. Use .overrideTypes<Array<YourType>> or .returns<Array<YourType>> (deprecated) for array results or .single() to convert the result to a single object";
}, {
	Error: "Type mismatch: Cannot cast single object to array type. Remove Array wrapper from return type or make sure you are not using .single() up in the calling chain";
}> extends infer ValidationResult ? ValidationResult extends true ? ContainsNull<Result$1> extends true ? NewResult | null : NewResult : ValidationResult : never;
type Simplify<T> = T extends object ? {
	[K in keyof T]: T[K];
} : T;
type ExplicitKeys<T> = {
	[K in keyof T]: string extends K ? never : K;
}[keyof T];
type MergeExplicit<New, Row> = {
	[K in ExplicitKeys<New> | ExplicitKeys<Row>]: K extends keyof New ? K extends keyof Row ? Row[K] extends SelectQueryError<string> ? New[K] : New[K] extends any[] ? Row[K] extends any[] ? Array<Simplify<MergeDeep<NonNullable<New[K][number]>, NonNullable<Row[K][number]>>>> : New[K] : IsPlainObject<NonNullable<New[K]>> extends true ? IsPlainObject<NonNullable<Row[K]>> extends true ? ContainsNull<New[K]> extends true ? 
	// If the override wants to preserve optionality
	Simplify<MergeDeep<NonNullable<New[K]>, NonNullable<Row[K]>>> | null : Simplify<MergeDeep<New[K], NonNullable<Row[K]>>> : New[K] : New[K] : New[K] : K extends keyof Row ? Row[K] : never;
};
type MergeDeep<New, Row> = Simplify<MergeExplicit<New, Row> & (string extends keyof Row ? {
	[K: string]: Row[string];
} : {})>;
type IsPlainObject<T> = T extends any[] ? false : T extends object ? true : false;
type MergePartialResult<NewResult, Result$1, Options> = Options extends {
	merge: true;
} ? Result$1 extends any[] ? NewResult extends any[] ? Array<Simplify<MergeDeep<NewResult[number], Result$1[number]>>> : never : Simplify<MergeDeep<NewResult, Result$1>> : NewResult;
declare abstract class PostgrestBuilder<ClientOptions extends ClientServerOptions, Result$1, ThrowOnError extends boolean = false> implements PromiseLike<ThrowOnError extends true ? PostgrestResponseSuccess<Result$1> : PostgrestSingleResponse<Result$1>> {
	protected method: "GET" | "HEAD" | "POST" | "PATCH" | "DELETE";
	protected url: URL;
	protected headers: Headers;
	protected schema?: string;
	protected body?: unknown;
	protected shouldThrowOnError: boolean;
	protected signal?: AbortSignal;
	protected fetch: Fetch$1;
	protected isMaybeSingle: boolean;
	/**
	 * Creates a builder configured for a specific PostgREST request.
	 *
	 * @example
	 * ```ts
	 * import PostgrestQueryBuilder from 'velte-client'
	 *
	 * const builder = new PostgrestQueryBuilder(
	 *   new URL('http://127.0.0.1:24000/rest/v1/users'),
	 *   { headers: new Headers({ apikey: 'public-anon-key' }) }
	 * )
	 * ```
	 */
	constructor(builder: {
		method: "GET" | "HEAD" | "POST" | "PATCH" | "DELETE";
		url: URL;
		headers: HeadersInit;
		schema?: string;
		body?: unknown;
		shouldThrowOnError?: boolean;
		signal?: AbortSignal;
		fetch?: Fetch$1;
		isMaybeSingle?: boolean;
	});
	/**
	 * If there's an error with the query, throwOnError will reject the promise by
	 * throwing the error instead of returning it as part of a successful response.
	 *
	 */
	throwOnError(): this & PostgrestBuilder<ClientOptions, Result$1, true>;
	/**
	 * Set an HTTP header for the request.
	 */
	setHeader(name: string, value: string): this;
	then<TResult1 = (ThrowOnError extends true ? PostgrestResponseSuccess<Result$1> : PostgrestSingleResponse<Result$1>), TResult2 = never>(onfulfilled?: ((value: ThrowOnError extends true ? PostgrestResponseSuccess<Result$1> : PostgrestSingleResponse<Result$1>) => TResult1 | PromiseLike<TResult1>) | undefined | null, onrejected?: ((reason: any) => TResult2 | PromiseLike<TResult2>) | undefined | null): PromiseLike<TResult1 | TResult2>;
	/**
	 * Override the type of the returned `data`.
	 *
	 * @typeParam NewResult - The new result type to override with
	 * @deprecated Use overrideTypes<yourType, { merge: false }>() method at the end of your call chain instead
	 */
	returns<NewResult>(): PostgrestBuilder<ClientOptions, CheckMatchingArrayTypes<Result$1, NewResult>, ThrowOnError>;
	/**
	 * Override the type of the returned `data` field in the response.
	 *
	 * @typeParam NewResult - The new type to cast the response data to
	 * @typeParam Options - Optional type configuration (defaults to { merge: true })
	 * @typeParam Options.merge - When true, merges the new type with existing return type. When false, replaces the existing types entirely (defaults to true)
	 * @example
	 * ```typescript
	 * // Merge with existing types (default behavior)
	 * const query = velte
	 *   .from('users')
	 *   .select()
	 *   .overrideTypes<{ custom_field: string }>()
	 *
	 * // Replace existing types completely
	 * const replaceQuery = velte
	 *   .from('users')
	 *   .select()
	 *   .overrideTypes<{ id: number; name: string }, { merge: false }>()
	 * ```
	 * @returns A PostgrestBuilder instance with the new type
	 */
	overrideTypes<NewResult, Options extends {
		merge?: boolean;
	} = {
		merge: true;
	}>(): PostgrestBuilder<ClientOptions, IsValidResultOverride<Result$1, NewResult, false, false> extends true ? ContainsNull<Result$1> extends true ? MergePartialResult<NewResult, NonNullable<Result$1>, Options> | null : MergePartialResult<NewResult, Result$1, Options> : CheckMatchingArrayTypes<Result$1, NewResult>, ThrowOnError>;
}
type IsPostgrest13<PostgrestVersion extends string | undefined> = PostgrestVersion extends `13${string}` ? true : false;
type IsPostgrest14<PostgrestVersion extends string | undefined> = PostgrestVersion extends `14${string}` ? true : false;
type IsPostgrestVersionGreaterThan12<PostgrestVersion extends string | undefined> = IsPostgrest13<PostgrestVersion> extends true ? true : IsPostgrest14<PostgrestVersion> extends true ? true : false;
type MaxAffectedEnabled<PostgrestVersion extends string | undefined> = IsPostgrestVersionGreaterThan12<PostgrestVersion> extends true ? true : false;
type SpreadOnManyEnabled<PostgrestVersion extends string | undefined> = IsPostgrestVersionGreaterThan12<PostgrestVersion> extends true ? true : false;
type GetResult<Schema extends GenericSchema, Row extends Record<string, unknown>, RelationName, Relationships, Query extends string, ClientOptions extends ClientServerOptions> = IsAny$1<Schema> extends true ? ParseQuery<Query> extends infer ParsedQuery ? ParsedQuery extends Ast.Node[] ? RelationName extends string ? ProcessNodesWithoutSchema<ParsedQuery> : any : ParsedQuery : any : Relationships extends null ? ParseQuery<Query> extends infer ParsedQuery ? ParsedQuery extends Ast.Node[] ? RPCCallNodes<ParsedQuery, RelationName extends string ? RelationName : "rpc_call", Row> : ParsedQuery : Row : ParseQuery<Query> extends infer ParsedQuery ? ParsedQuery extends Ast.Node[] ? RelationName extends string ? Relationships extends GenericRelationship[] ? ProcessNodes<ClientOptions, Schema, Row, RelationName, Relationships, ParsedQuery> : SelectQueryError<"Invalid Relationships cannot infer result type"> : SelectQueryError<"Invalid RelationName cannot infer result type"> : ParsedQuery : never;
type ProcessSimpleFieldWithoutSchema<Field$1 extends Ast.FieldNode> = Field$1["aggregateFunction"] extends AggregateFunctions ? {
	[K in GetFieldNodeResultName<Field$1>]: Field$1["castType"] extends PostgreSQLTypes ? TypeScriptTypes<Field$1["castType"]> : number;
} : {
	[K in GetFieldNodeResultName<Field$1>]: Field$1["castType"] extends PostgreSQLTypes ? TypeScriptTypes<Field$1["castType"]> : any;
};
type ProcessFieldNodeWithoutSchema<Node$1 extends Ast.FieldNode> = IsNonEmptyArray<Node$1["children"]> extends true ? {
	[K in GetFieldNodeResultName<Node$1>]: Node$1["children"] extends Ast.Node[] ? ProcessNodesWithoutSchema<Node$1["children"]>[] : ProcessSimpleFieldWithoutSchema<Node$1>;
} : ProcessSimpleFieldWithoutSchema<Node$1>;
type ProcessNodeWithoutSchema<Node$1 extends Ast.Node> = Node$1 extends Ast.StarNode ? any : Node$1 extends Ast.SpreadNode ? Node$1["target"]["children"] extends Ast.StarNode[] ? any : Node$1["target"]["children"] extends Ast.FieldNode[] ? {
	[P in Node$1["target"]["children"][number] as GetFieldNodeResultName<P>]: P["castType"] extends PostgreSQLTypes ? TypeScriptTypes<P["castType"]> : any;
} : any : Node$1 extends Ast.FieldNode ? ProcessFieldNodeWithoutSchema<Node$1> : any;
type ProcessNodesWithoutSchema<Nodes$1 extends Ast.Node[], Acc extends Record<string, unknown> = {}> = Nodes$1 extends [
	infer FirstNode,
	...infer RestNodes
] ? FirstNode extends Ast.Node ? RestNodes extends Ast.Node[] ? ProcessNodeWithoutSchema<FirstNode> extends infer FieldResult ? FieldResult extends Record<string, unknown> ? ProcessNodesWithoutSchema<RestNodes, Acc & FieldResult> : FieldResult : any : any : any : Prettify<Acc>;
type ProcessRPCNode<Row extends Record<string, unknown>, RelationName extends string, NodeType extends Ast.Node> = NodeType["type"] extends Ast.StarNode["type"] ? Row : NodeType["type"] extends Ast.FieldNode["type"] ? ProcessSimpleField<Row, RelationName, Extract<NodeType, Ast.FieldNode>> : SelectQueryError<"RPC Unsupported node type.">;
type RPCCallNodes<Nodes$1 extends Ast.Node[], RelationName extends string, Row extends Record<string, unknown>, Acc extends Record<string, unknown> = {}> = Nodes$1 extends [
	infer FirstNode,
	...infer RestNodes
] ? FirstNode extends Ast.Node ? RestNodes extends Ast.Node[] ? ProcessRPCNode<Row, RelationName, FirstNode> extends infer FieldResult ? FieldResult extends Record<string, unknown> ? RPCCallNodes<RestNodes, RelationName, Row, Acc & FieldResult> : FieldResult extends SelectQueryError<infer E> ? SelectQueryError<E> : SelectQueryError<"Could not retrieve a valid record or error value"> : SelectQueryError<"Processing node failed."> : SelectQueryError<"Invalid rest nodes array in RPC call"> : SelectQueryError<"Invalid first node in RPC call"> : Prettify<Acc>;
type ProcessNodes<ClientOptions extends ClientServerOptions, Schema extends GenericSchema, Row extends Record<string, unknown>, RelationName extends string, Relationships extends GenericRelationship[], Nodes$1 extends Ast.Node[], Acc extends Record<string, unknown> = {}> = CheckDuplicateEmbededReference<Schema, RelationName, Relationships, Nodes$1> extends false ? Nodes$1 extends [
	infer FirstNode,
	...infer RestNodes
] ? FirstNode extends Ast.Node ? RestNodes extends Ast.Node[] ? ProcessNode<ClientOptions, Schema, Row, RelationName, Relationships, FirstNode> extends infer FieldResult ? FieldResult extends Record<string, unknown> ? ProcessNodes<ClientOptions, Schema, Row, RelationName, Relationships, RestNodes, Acc & FieldResult> : FieldResult extends SelectQueryError<infer E> ? SelectQueryError<E> : SelectQueryError<"Could not retrieve a valid record or error value"> : SelectQueryError<"Processing node failed."> : SelectQueryError<"Invalid rest nodes array type in ProcessNodes"> : SelectQueryError<"Invalid first node type in ProcessNodes"> : Prettify<Acc> : Prettify<CheckDuplicateEmbededReference<Schema, RelationName, Relationships, Nodes$1>>;
type ProcessNode<ClientOptions extends ClientServerOptions, Schema extends GenericSchema, Row extends Record<string, unknown>, RelationName extends string, Relationships extends GenericRelationship[], NodeType extends Ast.Node> = NodeType["type"] extends Ast.StarNode["type"] ? GetComputedFields<Schema, RelationName> extends never ? Row : Omit<Row, GetComputedFields<Schema, RelationName>> : NodeType["type"] extends Ast.SpreadNode["type"] ? ProcessSpreadNode<ClientOptions, Schema, Row, RelationName, Relationships, Extract<NodeType, Ast.SpreadNode>> : NodeType["type"] extends Ast.FieldNode["type"] ? ProcessFieldNode<ClientOptions, Schema, Row, RelationName, Relationships, Extract<NodeType, Ast.FieldNode>> : SelectQueryError<"Unsupported node type.">;
type ProcessFieldNode<ClientOptions extends ClientServerOptions, Schema extends GenericSchema, Row extends Record<string, unknown>, RelationName extends string, Relationships extends GenericRelationship[], Field$1 extends Ast.FieldNode> = Field$1["children"] extends [
] ? {} : IsNonEmptyArray<Field$1["children"]> extends true ? ProcessEmbeddedResource<ClientOptions, Schema, Relationships, Field$1, RelationName> : ProcessSimpleField<Row, RelationName, Field$1>;
type ResolveJsonPathType<Value, Path extends string | undefined, CastType$1 extends PostgreSQLTypes> = Path extends string ? JsonPathToType<Value, Path> extends never ? TypeScriptTypes<CastType$1> : JsonPathToType<Value, Path> extends infer PathResult ? PathResult extends string ? PathResult : IsStringUnion<PathResult> extends true ? PathResult : CastType$1 extends "json" ? PathResult : TypeScriptTypes<CastType$1> : TypeScriptTypes<CastType$1> : TypeScriptTypes<CastType$1>;
type ProcessSimpleField<Row extends Record<string, unknown>, RelationName extends string, Field$1 extends Ast.FieldNode> = Field$1["name"] extends keyof Row | "count" ? Field$1["aggregateFunction"] extends AggregateFunctions ? {
	[K in GetFieldNodeResultName<Field$1>]: Field$1["castType"] extends PostgreSQLTypes ? TypeScriptTypes<Field$1["castType"]> : number;
} : {
	[K in GetFieldNodeResultName<Field$1>]: Field$1["castType"] extends PostgreSQLTypes ? ResolveJsonPathType<Row[Field$1["name"]], Field$1["jsonPath"], Field$1["castType"]> : Row[Field$1["name"]];
} : SelectQueryError<`column '${Field$1["name"]}' does not exist on '${RelationName}'.`>;
type ProcessEmbeddedResource<ClientOptions extends ClientServerOptions, Schema extends GenericSchema, Relationships extends GenericRelationship[], Field$1 extends Ast.FieldNode, CurrentTableOrView extends keyof TablesAndViews$2<Schema> & string> = ResolveRelationship<Schema, Relationships, Field$1, CurrentTableOrView> extends infer Resolved ? Resolved extends {
	referencedTable: Pick<GenericTable, "Row" | "Relationships">;
	relation: GenericRelationship & {
		match: "refrel" | "col" | "fkname" | "func";
	};
	direction: string;
} ? ProcessEmbeddedResourceResult<ClientOptions, Schema, Resolved, Field$1, CurrentTableOrView> : {
	[K in GetFieldNodeResultName<Field$1>]: Resolved;
} : {
	[K in GetFieldNodeResultName<Field$1>]: SelectQueryError<"Failed to resolve relationship."> & string;
};
type ProcessEmbeddedResourceResult<ClientOptions extends ClientServerOptions, Schema extends GenericSchema, Resolved$1 extends {
	referencedTable: Pick<GenericTable, "Row" | "Relationships">;
	relation: GenericRelationship & {
		match: "refrel" | "col" | "fkname" | "func";
		isNotNullable?: boolean;
		referencedRelation: string;
		isSetofReturn?: boolean;
	};
	direction: string;
}, Field$1 extends Ast.FieldNode, CurrentTableOrView extends keyof TablesAndViews$2<Schema>> = ProcessNodes<ClientOptions, Schema, Resolved$1["referencedTable"]["Row"], Resolved$1["relation"]["match"] extends "func" ? Resolved$1["relation"]["referencedRelation"] : Field$1["name"], Resolved$1["referencedTable"]["Relationships"], Field$1["children"] extends undefined ? [
] : Exclude<Field$1["children"], undefined> extends Ast.Node[] ? Exclude<Field$1["children"], undefined> : [
]> extends infer ProcessedChildren ? {
	[K in GetFieldNodeResultName<Field$1>]: Resolved$1["direction"] extends "forward" ? Field$1 extends {
		innerJoin: true;
	} ? Resolved$1["relation"]["isOneToOne"] extends true ? ProcessedChildren : ProcessedChildren[] : Resolved$1["relation"]["isOneToOne"] extends true ? Resolved$1["relation"]["match"] extends "func" ? Resolved$1["relation"]["isNotNullable"] extends true ? Resolved$1["relation"]["isSetofReturn"] extends true ? ProcessedChildren : {
		[P in keyof ProcessedChildren]: ProcessedChildren[P] | null;
	} : ProcessedChildren | null : ProcessedChildren | null : ProcessedChildren[] : Resolved$1["relation"]["referencedRelation"] extends CurrentTableOrView ? Resolved$1["relation"]["match"] extends "col" ? IsRelationNullable<TablesAndViews$2<Schema>[CurrentTableOrView], Resolved$1["relation"]> extends true ? ProcessedChildren | null : ProcessedChildren : ProcessedChildren[] : IsRelationNullable<TablesAndViews$2<Schema>[CurrentTableOrView], Resolved$1["relation"]> extends true ? Field$1 extends {
		innerJoin: true;
	} ? ProcessedChildren : ProcessedChildren | null : ProcessedChildren;
} : {
	[K in GetFieldNodeResultName<Field$1>]: SelectQueryError<"Failed to process embedded resource nodes."> & string;
};
type ProcessSpreadNode<ClientOptions extends ClientServerOptions, Schema extends GenericSchema, Row extends Record<string, unknown>, RelationName extends string, Relationships extends GenericRelationship[], Spread extends Ast.SpreadNode> = ProcessNode<ClientOptions, Schema, Row, RelationName, Relationships, Spread["target"]> extends infer Result ? Result extends SelectQueryError<infer E> ? SelectQueryError<E> : ExtractFirstProperty<Result> extends unknown[] ? SpreadOnManyEnabled<ClientOptions["PostgrestVersion"]> extends true ? ProcessManyToManySpreadNodeResult<Result> : {
	[K in Spread["target"]["name"]]: SelectQueryError<`"${RelationName}" and "${Spread["target"]["name"]}" do not form a many-to-one or one-to-one relationship spread not possible`>;
} : ProcessSpreadNodeResult<Result> : never;
type ProcessManyToManySpreadNodeResult<Result$1> = Result$1 extends Record<string, SelectQueryError<string> | null> ? Result$1 : ExtractFirstProperty<Result$1> extends infer SpreadedObject ? SpreadedObject extends Array<Record<string, unknown>> ? {
	[K in keyof SpreadedObject[number]]: Array<SpreadedObject[number][K]>;
} : SelectQueryError<"An error occurred spreading the many-to-many object"> : SelectQueryError<"An error occurred spreading the many-to-many object">;
type ProcessSpreadNodeResult<Result$1> = Result$1 extends Record<string, SelectQueryError<string> | null> ? Result$1 : ExtractFirstProperty<Result$1> extends infer SpreadedObject ? ContainsNull<SpreadedObject> extends true ? Exclude<{
	[K in keyof SpreadedObject]: SpreadedObject[K] | null;
}, null> : Exclude<{
	[K in keyof SpreadedObject]: SpreadedObject[K];
}, null> : SelectQueryError<"An error occurred spreading the object">;
declare class PostgrestTransformBuilder<ClientOptions extends ClientServerOptions, Schema extends GenericSchema, Row extends Record<string, unknown>, Result$1, RelationName = unknown, Relationships = unknown, Method = unknown> extends PostgrestBuilder<ClientOptions, Result$1> {
	/**
	 * Perform a SELECT on the query result.
	 *
	 * By default, `.insert()`, `.update()`, `.upsert()`, and `.delete()` do not
	 * return modified rows. By calling this method, modified rows are returned in
	 * `data`.
	 *
	 * @param columns - The columns to retrieve, separated by commas
	 */
	select<Query extends string = "*", NewResultOne = GetResult<Schema, Row, RelationName, Relationships, Query, ClientOptions>>(columns?: Query): PostgrestFilterBuilder<ClientOptions, Schema, Row, Method extends "RPC" ? Result$1 extends unknown[] ? NewResultOne[] : NewResultOne : NewResultOne[], RelationName, Relationships, Method>;
	order<ColumnName extends string & keyof Row>(column: ColumnName, options?: {
		ascending?: boolean;
		nullsFirst?: boolean;
		referencedTable?: undefined;
	}): this;
	order(column: string, options?: {
		ascending?: boolean;
		nullsFirst?: boolean;
		referencedTable?: string;
	}): this;
	/**
	 * @deprecated Use `options.referencedTable` instead of `options.foreignTable`
	 */
	order<ColumnName extends string & keyof Row>(column: ColumnName, options?: {
		ascending?: boolean;
		nullsFirst?: boolean;
		foreignTable?: undefined;
	}): this;
	/**
	 * @deprecated Use `options.referencedTable` instead of `options.foreignTable`
	 */
	order(column: string, options?: {
		ascending?: boolean;
		nullsFirst?: boolean;
		foreignTable?: string;
	}): this;
	/**
	 * Limit the query result by `count`.
	 *
	 * @param count - The maximum number of rows to return
	 * @param options - Named parameters
	 * @param options.referencedTable - Set this to limit rows of referenced
	 * tables instead of the parent table
	 * @param options.foreignTable - Deprecated, use `options.referencedTable`
	 * instead
	 */
	limit(count: number, { foreignTable, referencedTable }?: {
		foreignTable?: string;
		referencedTable?: string;
	}): this;
	/**
	 * Limit the query result by starting at an offset `from` and ending at the offset `to`.
	 * Only records within this range are returned.
	 * This respects the query order and if there is no order clause the range could behave unexpectedly.
	 * The `from` and `to` values are 0-based and inclusive: `range(1, 3)` will include the second, third
	 * and fourth rows of the query.
	 *
	 * @param from - The starting index from which to limit the result
	 * @param to - The last index to which to limit the result
	 * @param options - Named parameters
	 * @param options.referencedTable - Set this to limit rows of referenced
	 * tables instead of the parent table
	 * @param options.foreignTable - Deprecated, use `options.referencedTable`
	 * instead
	 */
	range(from: number, to: number, { foreignTable, referencedTable }?: {
		foreignTable?: string;
		referencedTable?: string;
	}): this;
	/**
	 * Set the AbortSignal for the fetch request.
	 *
	 * @param signal - The AbortSignal to use for the fetch request
	 */
	abortSignal(signal: AbortSignal): this;
	/**
	 * Return `data` as a single object instead of an array of objects.
	 *
	 * Query result must be one row (e.g. using `.limit(1)`), otherwise this
	 * returns an error.
	 */
	single<ResultOne = (Result$1 extends (infer ResultOne)[] ? ResultOne : never)>(): PostgrestBuilder<ClientOptions, ResultOne>;
	/**
	 * Return `data` as a single object instead of an array of objects.
	 *
	 * Query result must be zero or one row (e.g. using `.limit(1)`), otherwise
	 * this returns an error.
	 */
	maybeSingle<ResultOne = (Result$1 extends (infer ResultOne)[] ? ResultOne : never)>(): PostgrestBuilder<ClientOptions, ResultOne | null>;
	/**
	 * Return `data` as a string in CSV format.
	 */
	csv(): PostgrestBuilder<ClientOptions, string>;
	/**
	 * Return `data` as an object in [GeoJSON](https://geojson.org) format.
	 */
	geojson(): PostgrestBuilder<ClientOptions, Record<string, unknown>>;
	/**
	 * Return `data` as the EXPLAIN plan for the query.
	 *
	 * You need to enable the
	 * setting before using this method.
	 *
	 * @param options - Named parameters
	 *
	 * @param options.analyze - If `true`, the query will be executed and the
	 * actual run time will be returned
	 *
	 * @param options.verbose - If `true`, the query identifier will be returned
	 * and `data` will include the output columns of the query
	 *
	 * @param options.settings - If `true`, include information on configuration
	 * parameters that affect query planning
	 *
	 * @param options.buffers - If `true`, include information on buffer usage
	 *
	 * @param options.wal - If `true`, include information on WAL record generation
	 *
	 * @param options.format - The format of the output, can be `"text"` (default)
	 * or `"json"`
	 */
	explain({ analyze, verbose, settings, buffers, wal, format }?: {
		analyze?: boolean;
		verbose?: boolean;
		settings?: boolean;
		buffers?: boolean;
		wal?: boolean;
		format?: "json" | "text";
	}): PostgrestBuilder<ClientOptions, Record<string, unknown>[], false> | PostgrestBuilder<ClientOptions, string, false>;
	/**
	 * Rollback the query.
	 *
	 * `data` will still be returned, but the query is not committed.
	 */
	rollback(): this;
	/**
	 * Override the type of the returned `data`.
	 *
	 * @typeParam NewResult - The new result type to override with
	 * @deprecated Use overrideTypes<yourType, { merge: false }>() method at the end of your call chain instead
	 */
	returns<NewResult>(): PostgrestTransformBuilder<ClientOptions, Schema, Row, CheckMatchingArrayTypes<Result$1, NewResult>, RelationName, Relationships, Method>;
	/**
	 * Set the maximum number of rows that can be affected by the query.
	 * Only available in PostgREST v13+ and only works with PATCH and DELETE methods.
	 *
	 * @param value - The maximum number of rows that can be affected
	 */
	maxAffected(value: number): MaxAffectedEnabled<ClientOptions["PostgrestVersion"]> extends true ? Method extends "PATCH" | "DELETE" | "RPC" ? this : InvalidMethodError<"maxAffected method only available on update or delete"> : InvalidMethodError<"maxAffected method only available on postgrest 13+">;
}
type FilterOperator = "eq" | "neq" | "gt" | "gte" | "lt" | "lte" | "like" | "ilike" | "is" | "isdistinct" | "in" | "cs" | "cd" | "sl" | "sr" | "nxl" | "nxr" | "adj" | "ov" | "fts" | "plfts" | "phfts" | "wfts" | "match" | "imatch";
type IsStringOperator<Path extends string> = Path extends `${string}->>${string}` ? true : false;
type ResolveFilterValue<Schema extends GenericSchema, Row extends Record<string, unknown>, ColumnName extends string> = ColumnName extends `${infer RelationshipTable}.${infer Remainder}` ? Remainder extends `${infer _}.${infer _}` ? ResolveFilterValue<Schema, Row, Remainder> : ResolveFilterRelationshipValue<Schema, RelationshipTable, Remainder> : ColumnName extends keyof Row ? Row[ColumnName] : IsStringOperator<ColumnName> extends true ? string : JsonPathToType<Row, JsonPathToAccessor<ColumnName>> extends infer JsonPathValue ? JsonPathValue extends never ? never : JsonPathValue : never;
type ResolveFilterRelationshipValue<Schema extends GenericSchema, RelationshipTable$1 extends string, RelationshipColumn extends string> = Schema["Tables"] & Schema["Views"] extends infer TablesAndViews ? RelationshipTable$1 extends keyof TablesAndViews ? "Row" extends keyof TablesAndViews[RelationshipTable$1] ? RelationshipColumn extends keyof TablesAndViews[RelationshipTable$1]["Row"] ? TablesAndViews[RelationshipTable$1]["Row"][RelationshipColumn] : unknown : unknown : unknown : never;
type InvalidMethodError<S extends string> = {
	Error: S;
};
declare class PostgrestFilterBuilder<ClientOptions extends ClientServerOptions, Schema extends GenericSchema, Row extends Record<string, unknown>, Result$1, RelationName = unknown, Relationships = unknown, Method = unknown> extends PostgrestTransformBuilder<ClientOptions, Schema, Row, Result$1, RelationName, Relationships, Method> {
	/**
	 * Match only rows where `column` is equal to `value`.
	 *
	 * To check if the value of `column` is NULL, you should use `.is()` instead.
	 *
	 * @param column - The column to filter on
	 * @param value - The value to filter with
	 */
	eq<ColumnName extends string>(column: ColumnName, value: ResolveFilterValue<Schema, Row, ColumnName> extends never ? NonNullable<unknown> : ResolveFilterValue<Schema, Row, ColumnName> extends infer ResolvedFilterValue ? NonNullable<ResolvedFilterValue> : never): this;
	/**
	 * Match only rows where `column` is not equal to `value`.
	 *
	 * @param column - The column to filter on
	 * @param value - The value to filter with
	 */
	neq<ColumnName extends string>(column: ColumnName, value: ResolveFilterValue<Schema, Row, ColumnName> extends never ? unknown : ResolveFilterValue<Schema, Row, ColumnName> extends infer ResolvedFilterValue ? ResolvedFilterValue : never): this;
	gt<ColumnName extends string & keyof Row>(column: ColumnName, value: Row[ColumnName]): this;
	gt(column: string, value: unknown): this;
	gte<ColumnName extends string & keyof Row>(column: ColumnName, value: Row[ColumnName]): this;
	gte(column: string, value: unknown): this;
	lt<ColumnName extends string & keyof Row>(column: ColumnName, value: Row[ColumnName]): this;
	lt(column: string, value: unknown): this;
	lte<ColumnName extends string & keyof Row>(column: ColumnName, value: Row[ColumnName]): this;
	lte(column: string, value: unknown): this;
	like<ColumnName extends string & keyof Row>(column: ColumnName, pattern: string): this;
	like(column: string, pattern: string): this;
	likeAllOf<ColumnName extends string & keyof Row>(column: ColumnName, patterns: readonly string[]): this;
	likeAllOf(column: string, patterns: readonly string[]): this;
	likeAnyOf<ColumnName extends string & keyof Row>(column: ColumnName, patterns: readonly string[]): this;
	likeAnyOf(column: string, patterns: readonly string[]): this;
	ilike<ColumnName extends string & keyof Row>(column: ColumnName, pattern: string): this;
	ilike(column: string, pattern: string): this;
	ilikeAllOf<ColumnName extends string & keyof Row>(column: ColumnName, patterns: readonly string[]): this;
	ilikeAllOf(column: string, patterns: readonly string[]): this;
	ilikeAnyOf<ColumnName extends string & keyof Row>(column: ColumnName, patterns: readonly string[]): this;
	ilikeAnyOf(column: string, patterns: readonly string[]): this;
	regexMatch<ColumnName extends string & keyof Row>(column: ColumnName, pattern: string): this;
	regexMatch(column: string, pattern: string): this;
	regexIMatch<ColumnName extends string & keyof Row>(column: ColumnName, pattern: string): this;
	regexIMatch(column: string, pattern: string): this;
	is<ColumnName extends string & keyof Row>(column: ColumnName, value: Row[ColumnName] & (boolean | null)): this;
	is(column: string, value: boolean | null): this;
	/**
	 * Match only rows where `column` IS DISTINCT FROM `value`.
	 *
	 * Unlike `.neq()`, this treats `NULL` as a comparable value. Two `NULL` values
	 * are considered equal (not distinct), and comparing `NULL` with any non-NULL
	 * value returns true (distinct).
	 *
	 * @param column - The column to filter on
	 * @param value - The value to filter with
	 */
	isDistinct<ColumnName extends string>(column: ColumnName, value: ResolveFilterValue<Schema, Row, ColumnName> extends never ? unknown : ResolveFilterValue<Schema, Row, ColumnName> extends infer ResolvedFilterValue ? ResolvedFilterValue : never): this;
	/**
	 * Match only rows where `column` is included in the `values` array.
	 *
	 * @param column - The column to filter on
	 * @param values - The values array to filter with
	 */
	in<ColumnName extends string>(column: ColumnName, values: ReadonlyArray<ResolveFilterValue<Schema, Row, ColumnName> extends never ? unknown : ResolveFilterValue<Schema, Row, ColumnName> extends infer ResolvedFilterValue ? ResolvedFilterValue : never>): this;
	/**
	 * Match only rows where `column` is NOT included in the `values` array.
	 *
	 * @param column - The column to filter on
	 * @param values - The values array to filter with
	 */
	notIn<ColumnName extends string>(column: ColumnName, values: ReadonlyArray<ResolveFilterValue<Schema, Row, ColumnName> extends never ? unknown : ResolveFilterValue<Schema, Row, ColumnName> extends infer ResolvedFilterValue ? ResolvedFilterValue : never>): this;
	contains<ColumnName extends string & keyof Row>(column: ColumnName, value: string | ReadonlyArray<Row[ColumnName]> | Record<string, unknown>): this;
	contains(column: string, value: string | readonly unknown[] | Record<string, unknown>): this;
	containedBy<ColumnName extends string & keyof Row>(column: ColumnName, value: string | ReadonlyArray<Row[ColumnName]> | Record<string, unknown>): this;
	containedBy(column: string, value: string | readonly unknown[] | Record<string, unknown>): this;
	rangeGt<ColumnName extends string & keyof Row>(column: ColumnName, range: string): this;
	rangeGt(column: string, range: string): this;
	rangeGte<ColumnName extends string & keyof Row>(column: ColumnName, range: string): this;
	rangeGte(column: string, range: string): this;
	rangeLt<ColumnName extends string & keyof Row>(column: ColumnName, range: string): this;
	rangeLt(column: string, range: string): this;
	rangeLte<ColumnName extends string & keyof Row>(column: ColumnName, range: string): this;
	rangeLte(column: string, range: string): this;
	rangeAdjacent<ColumnName extends string & keyof Row>(column: ColumnName, range: string): this;
	rangeAdjacent(column: string, range: string): this;
	overlaps<ColumnName extends string & keyof Row>(column: ColumnName, value: string | ReadonlyArray<Row[ColumnName]>): this;
	overlaps(column: string, value: string | readonly unknown[]): this;
	textSearch<ColumnName extends string & keyof Row>(column: ColumnName, query: string, options?: {
		config?: string;
		type?: "plain" | "phrase" | "websearch";
	}): this;
	textSearch(column: string, query: string, options?: {
		config?: string;
		type?: "plain" | "phrase" | "websearch";
	}): this;
	match<ColumnName extends string & keyof Row>(query: Record<ColumnName, Row[ColumnName]>): this;
	match(query: Record<string, unknown>): this;
	not<ColumnName extends string & keyof Row>(column: ColumnName, operator: FilterOperator, value: Row[ColumnName]): this;
	not(column: string, operator: string, value: unknown): this;
	/**
	 * Match only rows which satisfy at least one of the filters.
	 *
	 * Unlike most filters, `filters` is used as-is and needs to follow [PostgREST
	 * syntax](https://postgrest.org/en/stable/api.html#operators). You also need
	 * to make sure it's properly sanitized.
	 *
	 * It's currently not possible to do an `.or()` filter across multiple tables.
	 *
	 * @param filters - The filters to use, following PostgREST syntax
	 * @param options - Named parameters
	 * @param options.referencedTable - Set this to filter on referenced tables
	 * instead of the parent table
	 * @param options.foreignTable - Deprecated, use `referencedTable` instead
	 */
	or(filters: string, { foreignTable, referencedTable }?: {
		foreignTable?: string;
		referencedTable?: string;
	}): this;
	filter<ColumnName extends string & keyof Row>(column: ColumnName, operator: `${"" | "not."}${FilterOperator}`, value: unknown): this;
	filter(column: string, operator: string, value: unknown): this;
}
declare class PostgrestQueryBuilder<ClientOptions extends ClientServerOptions, Schema extends GenericSchema, Relation$1 extends GenericTable | GenericView, RelationName = unknown, Relationships = (Relation$1 extends {
	Relationships: infer R;
} ? R : unknown)> {
	url: URL;
	headers: Headers;
	schema?: string;
	signal?: AbortSignal;
	fetch?: Fetch$1;
	/**
	 * Creates a query builder scoped to a Postgres table or view.
	 *
	 * @example
	 * ```ts
	 * import PostgrestQueryBuilder from 'velte-client'
	 *
	 * const query = new PostgrestQueryBuilder(
	 *   new URL('http://127.0.0.1:24000/rest/v1/users'),
	 *   { headers: { apikey: 'public-anon-key' } }
	 * )
	 * ```
	 */
	constructor(url: URL, { headers, schema, fetch }: {
		headers?: HeadersInit;
		schema?: string;
		fetch?: Fetch$1;
	});
	/**
	 * Clone URL and headers to prevent shared state between operations.
	 */
	private cloneRequestState;
	/**
	 * Perform a SELECT query on the table or view.
	 *
	 * @param columns - The columns to retrieve, separated by commas. Columns can be renamed when returned with `customName:columnName`
	 *
	 * @param options - Named parameters
	 *
	 * @param options.head - When set to `true`, `data` will not be returned.
	 * Useful if you only need the count.
	 *
	 * @param options.count - Count algorithm to use to count rows in the table or view.
	 *
	 * `"exact"`: Exact but slow count algorithm. Performs a `COUNT(*)` under the
	 * hood.
	 *
	 * `"planned"`: Approximated but fast count algorithm. Uses the Postgres
	 * statistics under the hood.
	 *
	 * `"estimated"`: Uses exact count for low numbers and planned count for high
	 * numbers.
	 */
	select<Query extends string = "*", ResultOne = GetResult<Schema, Relation$1["Row"], RelationName, Relationships, Query, ClientOptions>>(columns?: Query, options?: {
		head?: boolean;
		count?: "exact" | "planned" | "estimated";
	}): PostgrestFilterBuilder<ClientOptions, Schema, Relation$1["Row"], ResultOne[], RelationName, Relationships, "GET">;
	insert<Row extends (Relation$1 extends {
		Insert: unknown;
	} ? Relation$1["Insert"] : never)>(values: Row, options?: {
		count?: "exact" | "planned" | "estimated";
	}): PostgrestFilterBuilder<ClientOptions, Schema, Relation$1["Row"], null, RelationName, Relationships, "POST">;
	insert<Row extends (Relation$1 extends {
		Insert: unknown;
	} ? Relation$1["Insert"] : never)>(values: Row[], options?: {
		count?: "exact" | "planned" | "estimated";
		defaultToNull?: boolean;
	}): PostgrestFilterBuilder<ClientOptions, Schema, Relation$1["Row"], null, RelationName, Relationships, "POST">;
	upsert<Row extends (Relation$1 extends {
		Insert: unknown;
	} ? Relation$1["Insert"] : never)>(values: Row, options?: {
		onConflict?: string;
		ignoreDuplicates?: boolean;
		count?: "exact" | "planned" | "estimated";
	}): PostgrestFilterBuilder<ClientOptions, Schema, Relation$1["Row"], null, RelationName, Relationships, "POST">;
	upsert<Row extends (Relation$1 extends {
		Insert: unknown;
	} ? Relation$1["Insert"] : never)>(values: Row[], options?: {
		onConflict?: string;
		ignoreDuplicates?: boolean;
		count?: "exact" | "planned" | "estimated";
		defaultToNull?: boolean;
	}): PostgrestFilterBuilder<ClientOptions, Schema, Relation$1["Row"], null, RelationName, Relationships, "POST">;
	/**
	 * Perform an UPDATE on the table or view.
	 *
	 * By default, updated rows are not returned. To return it, chain the call
	 * with `.select()` after filters.
	 *
	 * @param values - The values to update with
	 *
	 * @param options - Named parameters
	 *
	 * @param options.count - Count algorithm to use to count updated rows.
	 *
	 * `"exact"`: Exact but slow count algorithm. Performs a `COUNT(*)` under the
	 * hood.
	 *
	 * `"planned"`: Approximated but fast count algorithm. Uses the Postgres
	 * statistics under the hood.
	 *
	 * `"estimated"`: Uses exact count for low numbers and planned count for high
	 * numbers.
	 */
	update<Row extends (Relation$1 extends {
		Update: unknown;
	} ? Relation$1["Update"] : never)>(values: Row, { count }?: {
		count?: "exact" | "planned" | "estimated";
	}): PostgrestFilterBuilder<ClientOptions, Schema, Relation$1["Row"], null, RelationName, Relationships, "PATCH">;
	/**
	 * Perform a DELETE on the table or view.
	 *
	 * By default, deleted rows are not returned. To return it, chain the call
	 * with `.select()` after filters.
	 *
	 * @param options - Named parameters
	 *
	 * @param options.count - Count algorithm to use to count deleted rows.
	 *
	 * `"exact"`: Exact but slow count algorithm. Performs a `COUNT(*)` under the
	 * hood.
	 *
	 * `"planned"`: Approximated but fast count algorithm. Uses the Postgres
	 * statistics under the hood.
	 *
	 * `"estimated"`: Uses exact count for low numbers and planned count for high
	 * numbers.
	 */
	delete({ count }?: {
		count?: "exact" | "planned" | "estimated";
	}): PostgrestFilterBuilder<ClientOptions, Schema, Relation$1["Row"], null, RelationName, Relationships, "DELETE">;
}
type IsMatchingArgs<FnArgs extends GenericFunction["Args"], PassedArgs extends GenericFunction["Args"]> = [
	FnArgs
] extends [
	Record<PropertyKey, never>
] ? PassedArgs extends Record<PropertyKey, never> ? true : false : keyof PassedArgs extends keyof FnArgs ? PassedArgs extends FnArgs ? true : false : false;
type MatchingFunctionArgs<Fn$1 extends GenericFunction, Args extends GenericFunction["Args"]> = Fn$1 extends {
	Args: infer A extends GenericFunction["Args"];
} ? IsMatchingArgs<A, Args> extends true ? Fn$1 : never : false;
type FindMatchingFunctionByArgs<FnUnion, Args extends GenericFunction["Args"]> = FnUnion extends infer Fn extends GenericFunction ? MatchingFunctionArgs<Fn, Args> : false;
type TablesAndViews$1<Schema extends GenericSchema> = Schema["Tables"] & Exclude<Schema["Views"], "">;
type UnionToIntersection<U> = (U extends any ? (k: U) => void : never) extends ((k: infer I) => void) ? I : never;
type LastOf<T> = UnionToIntersection<T extends any ? () => T : never> extends (() => infer R) ? R : never;
type IsAny<T> = 0 extends 1 & T ? true : false;
type ExactMatch<T, S> = [
	T
] extends [
	S
] ? ([
	S
] extends [
	T
] ? true : false) : false;
type ExtractExactFunction<Fns, Args> = Fns extends infer F ? F extends GenericFunction ? ExactMatch<F["Args"], Args> extends true ? F : never : never : never;
type IsNever<T> = [
	T
] extends [
	never
] ? true : false;
type RpcFunctionNotFound<FnName> = {
	Row: any;
	Result: {
		error: true;
	} & "Couldn't infer function definition matching provided arguments";
	RelationName: FnName;
	Relationships: null;
};
type CrossSchemaError<TableRef extends string> = {
	error: true;
} & `Function returns SETOF from a different schema ('${TableRef}'). Use .overrideTypes<YourReturnType>() to specify the return type explicitly.`;
type GetRpcFunctionFilterBuilderByArgs<Schema extends GenericSchema, FnName extends string & keyof Schema["Functions"], Args> = {
	0: Schema["Functions"][FnName];
	1: IsAny<Schema> extends true ? any : IsNever<Args> extends true ? IsNever<ExtractExactFunction<Schema["Functions"][FnName], Args>> extends true ? LastOf<Schema["Functions"][FnName]> : ExtractExactFunction<Schema["Functions"][FnName], Args> : Args extends Record<PropertyKey, never> ? LastOf<Schema["Functions"][FnName]> : Args extends GenericFunction["Args"] ? IsNever<LastOf<FindMatchingFunctionByArgs<Schema["Functions"][FnName], Args>>> extends true ? LastOf<Schema["Functions"][FnName]> : LastOf<FindMatchingFunctionByArgs<Schema["Functions"][FnName], Args>> : ExtractExactFunction<Schema["Functions"][FnName], Args> extends GenericFunction ? ExtractExactFunction<Schema["Functions"][FnName], Args> : any;
}[1] extends infer Fn ? IsAny<Fn> extends true ? {
	Row: any;
	Result: any;
	RelationName: FnName;
	Relationships: null;
} : Fn extends GenericFunction ? {
	Row: Fn["SetofOptions"] extends GenericSetofOption ? Fn["SetofOptions"]["to"] extends keyof TablesAndViews$1<Schema> ? TablesAndViews$1<Schema>[Fn["SetofOptions"]["to"]]["Row"] : Fn["Returns"] extends any[] ? Fn["Returns"][number] extends Record<string, unknown> ? Fn["Returns"][number] : CrossSchemaError<Fn["SetofOptions"]["to"] & string> : Fn["Returns"] extends Record<string, unknown> ? Fn["Returns"] : CrossSchemaError<Fn["SetofOptions"]["to"] & string> : Fn["Returns"] extends any[] ? Fn["Returns"][number] extends Record<string, unknown> ? Fn["Returns"][number] : never : Fn["Returns"] extends Record<string, unknown> ? Fn["Returns"] : never;
	Result: Fn["SetofOptions"] extends GenericSetofOption ? Fn["SetofOptions"]["isSetofReturn"] extends true ? Fn["SetofOptions"]["isOneToOne"] extends true ? Fn["Returns"][] : Fn["Returns"] : Fn["Returns"] : Fn["Returns"];
	RelationName: Fn["SetofOptions"] extends GenericSetofOption ? Fn["SetofOptions"]["to"] : FnName;
	Relationships: Fn["SetofOptions"] extends GenericSetofOption ? Fn["SetofOptions"]["to"] extends keyof Schema["Tables"] ? Schema["Tables"][Fn["SetofOptions"]["to"]]["Relationships"] : Fn["SetofOptions"]["to"] extends keyof Schema["Views"] ? Schema["Views"][Fn["SetofOptions"]["to"]]["Relationships"] : null : null;
} : Fn extends false ? RpcFunctionNotFound<FnName> : RpcFunctionNotFound<FnName> : RpcFunctionNotFound<FnName>;
declare class PostgrestClient<Database = any, ClientOptions extends ClientServerOptions = (Database extends {
	__InternalSupabase: infer I extends ClientServerOptions;
} ? I : {}), SchemaName extends string & keyof Omit<Database, "__InternalSupabase"> = ("public" extends keyof Omit<Database, "__InternalSupabase"> ? "public" : string & keyof Omit<Database, "__InternalSupabase">), Schema extends GenericSchema = (Omit<Database, "__InternalSupabase">[SchemaName] extends GenericSchema ? Omit<Database, "__InternalSupabase">[SchemaName] : any)> {
	url: string;
	headers: Headers;
	schemaName?: SchemaName;
	fetch?: Fetch$1;
	/**
	 * Creates a PostgREST client.
	 *
	 * @param url - URL of the PostgREST endpoint
	 * @param options - Named parameters
	 * @param options.headers - Custom headers
	 * @param options.schema - Postgres schema to switch to
	 * @param options.fetch - Custom fetch
	 * @example
	 * ```ts
	 * import PostgrestClient from 'velte-client'
	 *
	 * const postgrest = new PostgrestClient('http://127.0.0.1:24000/rest/v1', {
	 *   headers: { apikey: 'public-anon-key' },
	 *   schema: 'public',
	 * })
	 * ```
	 */
	constructor(url: string, { headers, schema, fetch }?: {
		headers?: HeadersInit;
		schema?: SchemaName;
		fetch?: Fetch$1;
	});
	from<TableName$1 extends string & keyof Schema["Tables"], Table extends Schema["Tables"][TableName$1]>(relation: TableName$1): PostgrestQueryBuilder<ClientOptions, Schema, Table, TableName$1>;
	from<ViewName extends string & keyof Schema["Views"], View extends Schema["Views"][ViewName]>(relation: ViewName): PostgrestQueryBuilder<ClientOptions, Schema, View, ViewName>;
	/**
	 * Select a schema to query or perform an function (rpc) call.
	 *
	 * The schema needs to be on the list of exposed schemas inside Velte.
	 *
	 * @param schema - The schema to query
	 */
	schema<DynamicSchema extends string & keyof Omit<Database, "__InternalSupabase">>(schema: DynamicSchema): PostgrestClient<Database, ClientOptions, DynamicSchema, Database[DynamicSchema] extends GenericSchema ? Database[DynamicSchema] : any>;
	/**
	 * Perform a function call.
	 *
	 * @param fn - The function name to call
	 * @param args - The arguments to pass to the function call
	 * @param options - Named parameters
	 * @param options.head - When set to `true`, `data` will not be returned.
	 * Useful if you only need the count.
	 * @param options.get - When set to `true`, the function will be called with
	 * read-only access mode.
	 * @param options.count - Count algorithm to use to count rows returned by the
	 * function. Only applicable for [set-returning
	 * functions](https://www.postgresql.org/docs/current/functions-srf.html).
	 *
	 * `"exact"`: Exact but slow count algorithm. Performs a `COUNT(*)` under the
	 * hood.
	 *
	 * `"planned"`: Approximated but fast count algorithm. Uses the Postgres
	 * statistics under the hood.
	 *
	 * `"estimated"`: Uses exact count for low numbers and planned count for high
	 * numbers.
	 *
	 * @example
	 * ```ts
	 * // For cross-schema functions where type inference fails, use overrideTypes:
	 * const { data } = await velte
	 *   .schema('schema_b')
	 *   .rpc('function_a', {})
	 *   .overrideTypes<{ id: string; user_id: string }[]>()
	 * ```
	 */
	rpc<FnName extends string & keyof Schema["Functions"], Args extends Schema["Functions"][FnName]["Args"] = never, FilterBuilder extends GetRpcFunctionFilterBuilderByArgs<Schema, FnName, Args> = GetRpcFunctionFilterBuilderByArgs<Schema, FnName, Args>>(fn: FnName, args?: Args, { head, get, count }?: {
		head?: boolean;
		get?: boolean;
		count?: "exact" | "planned" | "estimated";
	}): PostgrestFilterBuilder<ClientOptions, Schema, FilterBuilder["Row"], FilterBuilder["Result"], FilterBuilder["RelationName"], FilterBuilder["Relationships"], "RPC">;
}
export interface WebSocketLike {
	readonly CONNECTING: number;
	readonly OPEN: number;
	readonly CLOSING: number;
	readonly CLOSED: number;
	readonly readyState: number;
	readonly url: string;
	readonly protocol: string;
	/**
	 * Closes the socket, optionally providing a close code and reason.
	 */
	close(code?: number, reason?: string): void;
	/**
	 * Sends data through the socket using the underlying implementation.
	 */
	send(data: string | ArrayBufferLike | Blob | ArrayBufferView): void;
	onopen: ((this: any, ev: Event) => any) | null;
	onmessage: ((this: any, ev: MessageEvent) => any) | null;
	onclose: ((this: any, ev: CloseEvent) => any) | null;
	onerror: ((this: any, ev: Event) => any) | null;
	/**
	 * Registers an event listener on the socket (compatible with browser WebSocket API).
	 */
	addEventListener(type: string, listener: EventListener): void;
	/**
	 * Removes a previously registered event listener.
	 */
	removeEventListener(type: string, listener: EventListener): void;
	binaryType?: string;
	bufferedAmount?: number;
	extensions?: string;
	dispatchEvent?: (event: Event) => boolean;
}
/**
 * Utilities for creating WebSocket instances across runtimes.
 */
export declare class WebSocketFactory {
	/**
	 * Static-only utility – prevent instantiation.
	 */
	private constructor();
	private static detectEnvironment;
	/**
	 * Returns the best available WebSocket constructor for the current runtime.
	 *
	 * @example
	 * ```ts
	 * const WS = WebSocketFactory.getWebSocketConstructor()
	 * const socket = new WS('ws://127.0.0.1:24000/socket')
	 * ```
	 */
	static getWebSocketConstructor(): typeof WebSocket;
	/**
	 * Creates a WebSocket using the detected constructor.
	 *
	 * @example
	 * ```ts
	 * const socket = WebSocketFactory.createWebSocket('ws://127.0.0.1:24000/socket')
	 * ```
	 */
	static createWebSocket(url: string | URL, protocols?: string | string[]): WebSocketLike;
	/**
	 * Detects whether the runtime can establish WebSocket connections.
	 *
	 * @example
	 * ```ts
	 * if (!WebSocketFactory.isWebSocketSupported()) {
	 *   console.warn('Falling back to long polling')
	 * }
	 * ```
	 */
	static isWebSocketSupported(): boolean;
}
declare enum CHANNEL_STATES {
	closed = "closed",
	errored = "errored",
	joined = "joined",
	joining = "joining",
	leaving = "leaving"
}
declare enum CONNECTION_STATE {
	Connecting = "connecting",
	Open = "open",
	Closing = "closing",
	Closed = "closed"
}
type Msg<T> = {
	join_ref?: string | null;
	ref?: string | null;
	topic: string;
	event: string;
	payload: T;
};
declare class Serializer {
	HEADER_LENGTH: number;
	USER_BROADCAST_PUSH_META_LENGTH: number;
	KINDS: {
		userBroadcastPush: number;
		userBroadcast: number;
	};
	BINARY_ENCODING: number;
	JSON_ENCODING: number;
	BROADCAST_EVENT: string;
	allowedMetadataKeys: string[];
	constructor(allowedMetadataKeys?: string[] | null);
	encode(msg: Msg<{
		[key: string]: any;
	}>, callback: (result: ArrayBuffer | string) => any): any;
	private _binaryEncodeUserBroadcastPush;
	private _encodeBinaryUserBroadcastPush;
	private _encodeJsonUserBroadcastPush;
	private _encodeUserBroadcastPush;
	decode(rawPayload: ArrayBuffer | string, callback: Function): any;
	private _binaryDecode;
	private _decodeUserBroadcast;
	private _isArrayBuffer;
	private _pick;
}
declare class Timer {
	callback: Function;
	timerCalc: Function;
	timer: number | undefined;
	tries: number;
	constructor(callback: Function, timerCalc: Function);
	reset(): void;
	scheduleTimeout(): void;
}
declare class Push$1 {
	channel: RealtimeChannel;
	event: string;
	payload: {
		[key: string]: any;
	};
	timeout: number;
	sent: boolean;
	timeoutTimer: number | undefined;
	ref: string;
	receivedResp: {
		status: string;
		response: {
			[key: string]: any;
		};
	} | null;
	recHooks: {
		status: string;
		callback: Function;
	}[];
	refEvent: string | null;
	/**
	 * Initializes the Push
	 *
	 * @param channel The Channel
	 * @param event The event, for example `"phx_join"`
	 * @param payload The payload, for example `{user_id: 123}`
	 * @param timeout The push timeout in milliseconds
	 */
	constructor(channel: RealtimeChannel, event: string, payload?: {
		[key: string]: any;
	}, timeout?: number);
	resend(timeout: number): void;
	send(): void;
	updatePayload(payload: {
		[key: string]: any;
	}): void;
	receive(status: string, callback: Function): this;
	startTimeout(): void;
	trigger(status: string, response: any): void;
	destroy(): void;
	private _cancelRefEvent;
	private _cancelTimeout;
	private _matchReceive;
	private _hasReceived;
}
type PresenceOnJoinCallback = (key?: string, currentPresence?: any, newPresence?: any) => void;
type PresenceOnLeaveCallback = (key?: string, currentPresence?: any, newPresence?: any) => void;
interface PresenceOpts {
	events?: {
		state: string;
		diff: string;
	} | undefined;
}
type Presence<T extends {
	[key: string]: any;
} = {}> = {
	presence_ref: string;
} & T;
export type RealtimePresenceState<T extends {
	[key: string]: any;
} = {}> = {
	[key: string]: Presence<T>[];
};
export type RealtimePresenceJoinPayload<T extends {
	[key: string]: any;
}> = {
	event: `${REALTIME_PRESENCE_LISTEN_EVENTS.JOIN}`;
	key: string;
	currentPresences: Presence<T>[];
	newPresences: Presence<T>[];
};
export type RealtimePresenceLeavePayload<T extends {
	[key: string]: any;
}> = {
	event: `${REALTIME_PRESENCE_LISTEN_EVENTS.LEAVE}`;
	key: string;
	currentPresences: Presence<T>[];
	leftPresences: Presence<T>[];
};
export declare enum REALTIME_PRESENCE_LISTEN_EVENTS {
	SYNC = "sync",
	JOIN = "join",
	LEAVE = "leave"
}
type RawPresenceState = {
	[key: string]: {
		metas: {
			phx_ref?: string;
			phx_ref_prev?: string;
			[key: string]: any;
		}[];
	};
};
type RawPresenceDiff = {
	joins: RawPresenceState;
	leaves: RawPresenceState;
};
export declare class RealtimePresence {
	channel: RealtimeChannel;
	state: RealtimePresenceState;
	pendingDiffs: RawPresenceDiff[];
	joinRef: string | null;
	enabled: boolean;
	caller: {
		onJoin: PresenceOnJoinCallback;
		onLeave: PresenceOnLeaveCallback;
		onSync: () => void;
	};
	/**
	 * Creates a Presence helper that keeps the local presence state in sync with the server.
	 *
	 * @param channel - The realtime channel to bind to.
	 * @param opts - Optional custom event names, e.g. `{ events: { state: 'state', diff: 'diff' } }`.
	 *
	 * @example
	 * ```ts
	 * const presence = new RealtimePresence(channel)
	 *
	 * channel.on('presence', ({ event, key }) => {
	 *   console.log(`Presence ${event} on ${key}`)
	 * })
	 * ```
	 */
	constructor(channel: RealtimeChannel, opts?: PresenceOpts);
}
type ReplayOption = {
	since: number;
	limit?: number;
};
export type RealtimeChannelOptions = {
	config: {
		/**
		 * self option enables client to receive message it broadcast
		 * ack option instructs server to acknowledge that broadcast message was received
		 * replay option instructs server to replay broadcast messages
		 */
		broadcast?: {
			self?: boolean;
			ack?: boolean;
			replay?: ReplayOption;
		};
		/**
		 * key option is used to track presence payload across clients
		 */
		presence?: {
			key?: string;
			enabled?: boolean;
		};
		/**
		 * defines if the channel is private or not and if RLS policies will be used to check data
		 */
		private?: boolean;
	};
};
type RealtimeChangesPayloadBase = {
	schema: string;
	table: string;
};
type RealtimeBroadcastChangesPayloadBase = RealtimeChangesPayloadBase & {
	id: string;
};
type RealtimeBroadcastInsertPayload<T extends {
	[key: string]: any;
}> = RealtimeBroadcastChangesPayloadBase & {
	operation: `${REALTIME_POSTGRES_CHANGES_LISTEN_EVENT.INSERT}`;
	record: T;
	old_record: null;
};
type RealtimeBroadcastUpdatePayload<T extends {
	[key: string]: any;
}> = RealtimeBroadcastChangesPayloadBase & {
	operation: `${REALTIME_POSTGRES_CHANGES_LISTEN_EVENT.UPDATE}`;
	record: T;
	old_record: T;
};
type RealtimeBroadcastDeletePayload<T extends {
	[key: string]: any;
}> = RealtimeBroadcastChangesPayloadBase & {
	operation: `${REALTIME_POSTGRES_CHANGES_LISTEN_EVENT.DELETE}`;
	record: null;
	old_record: T;
};
type RealtimeBroadcastPayload<T extends {
	[key: string]: any;
}> = RealtimeBroadcastInsertPayload<T> | RealtimeBroadcastUpdatePayload<T> | RealtimeBroadcastDeletePayload<T>;
type RealtimePostgresChangesPayloadBase = {
	schema: string;
	table: string;
	commit_timestamp: string;
	errors: string[];
};
export type RealtimePostgresInsertPayload<T extends {
	[key: string]: any;
}> = RealtimePostgresChangesPayloadBase & {
	eventType: `${REALTIME_POSTGRES_CHANGES_LISTEN_EVENT.INSERT}`;
	new: T;
	old: {};
};
export type RealtimePostgresUpdatePayload<T extends {
	[key: string]: any;
}> = RealtimePostgresChangesPayloadBase & {
	eventType: `${REALTIME_POSTGRES_CHANGES_LISTEN_EVENT.UPDATE}`;
	new: T;
	old: Partial<T>;
};
export type RealtimePostgresDeletePayload<T extends {
	[key: string]: any;
}> = RealtimePostgresChangesPayloadBase & {
	eventType: `${REALTIME_POSTGRES_CHANGES_LISTEN_EVENT.DELETE}`;
	new: {};
	old: Partial<T>;
};
export type RealtimePostgresChangesPayload<T extends {
	[key: string]: any;
}> = RealtimePostgresInsertPayload<T> | RealtimePostgresUpdatePayload<T> | RealtimePostgresDeletePayload<T>;
export type RealtimePostgresChangesFilter<T extends `${REALTIME_POSTGRES_CHANGES_LISTEN_EVENT}`> = {
	/**
	 * The type of database change to listen to.
	 */
	event: T;
	/**
	 * The database schema to listen to.
	 */
	schema: string;
	/**
	 * The database table to listen to.
	 */
	table?: string;
	/**
	 * Receive database changes when filter is matched.
	 */
	filter?: string;
};
export type RealtimeChannelSendResponse = "ok" | "timed out" | "error";
export declare enum REALTIME_POSTGRES_CHANGES_LISTEN_EVENT {
	ALL = "*",
	INSERT = "INSERT",
	UPDATE = "UPDATE",
	DELETE = "DELETE"
}
export declare enum REALTIME_LISTEN_TYPES {
	BROADCAST = "broadcast",
	PRESENCE = "presence",
	POSTGRES_CHANGES = "postgres_changes",
	SYSTEM = "system"
}
export declare enum REALTIME_SUBSCRIBE_STATES {
	SUBSCRIBED = "SUBSCRIBED",
	TIMED_OUT = "TIMED_OUT",
	CLOSED = "CLOSED",
	CHANNEL_ERROR = "CHANNEL_ERROR"
}
export declare const REALTIME_CHANNEL_STATES: typeof CHANNEL_STATES;
/** A channel is the basic building block of Realtime
 * and narrows the scope of data flow to subscribed clients.
 * You can think of a channel as a chatroom where participants are able to see who's online
 * and send and receive messages.
 */
export declare class RealtimeChannel {
	/** Topic name can be any string. */
	topic: string;
	params: RealtimeChannelOptions;
	socket: RealtimeClient;
	bindings: {
		[key: string]: {
			type: string;
			filter: {
				[key: string]: any;
			};
			callback: Function;
			id?: string;
		}[];
	};
	timeout: number;
	state: CHANNEL_STATES;
	joinedOnce: boolean;
	joinPush: Push$1;
	rejoinTimer: Timer;
	pushBuffer: Push$1[];
	presence: RealtimePresence;
	broadcastEndpointURL: string;
	subTopic: string;
	private: boolean;
	/**
	 * Creates a channel that can broadcast messages, sync presence, and listen to Postgres changes.
	 *
	 * The topic determines which realtime stream you are subscribing to. Config options let you
	 * enable acknowledgement for broadcasts, presence tracking, or private channels.
	 *
	 * @example
	 * ```ts
	 * import RealtimeClient from 'velte-client'
	 *
	 * const client = new RealtimeClient('http://127.0.0.1:24000/realtime/v1', {
	 *   params: { apikey: 'public-anon-key' },
	 * })
	 * const channel = new RealtimeChannel('realtime:public:messages', { config: {} }, client)
	 * ```
	 */
	constructor(
	/** Topic name can be any string. */
	topic: string, params: RealtimeChannelOptions | undefined, socket: RealtimeClient);
	/** Subscribe registers your client with the server */
	subscribe(callback?: (status: REALTIME_SUBSCRIBE_STATES, err?: Error) => void, timeout?: number): RealtimeChannel;
	/**
	 * Returns the current presence state for this channel.
	 *
	 * The shape is a map keyed by presence key (for example a user id) where each entry contains the
	 * tracked metadata for that user.
	 */
	presenceState<T extends {
		[key: string]: any;
	} = {}>(): RealtimePresenceState<T>;
	/**
	 * Sends the supplied payload to the presence tracker so other subscribers can see that this
	 * client is online. Use `untrack` to stop broadcasting presence for the same key.
	 */
	track(payload: {
		[key: string]: any;
	}, opts?: {
		[key: string]: any;
	}): Promise<RealtimeChannelSendResponse>;
	/**
	 * Removes the current presence state for this client.
	 */
	untrack(opts?: {
		[key: string]: any;
	}): Promise<RealtimeChannelSendResponse>;
	/**
	 * Creates an event handler that listens to changes.
	 */
	on(type: `${REALTIME_LISTEN_TYPES.PRESENCE}`, filter: {
		event: `${REALTIME_PRESENCE_LISTEN_EVENTS.SYNC}`;
	}, callback: () => void): RealtimeChannel;
	on<T extends {
		[key: string]: any;
	}>(type: `${REALTIME_LISTEN_TYPES.PRESENCE}`, filter: {
		event: `${REALTIME_PRESENCE_LISTEN_EVENTS.JOIN}`;
	}, callback: (payload: RealtimePresenceJoinPayload<T>) => void): RealtimeChannel;
	on<T extends {
		[key: string]: any;
	}>(type: `${REALTIME_LISTEN_TYPES.PRESENCE}`, filter: {
		event: `${REALTIME_PRESENCE_LISTEN_EVENTS.LEAVE}`;
	}, callback: (payload: RealtimePresenceLeavePayload<T>) => void): RealtimeChannel;
	on<T extends {
		[key: string]: any;
	}>(type: `${REALTIME_LISTEN_TYPES.POSTGRES_CHANGES}`, filter: RealtimePostgresChangesFilter<`${REALTIME_POSTGRES_CHANGES_LISTEN_EVENT.ALL}`>, callback: (payload: RealtimePostgresChangesPayload<T>) => void): RealtimeChannel;
	on<T extends {
		[key: string]: any;
	}>(type: `${REALTIME_LISTEN_TYPES.POSTGRES_CHANGES}`, filter: RealtimePostgresChangesFilter<`${REALTIME_POSTGRES_CHANGES_LISTEN_EVENT.INSERT}`>, callback: (payload: RealtimePostgresInsertPayload<T>) => void): RealtimeChannel;
	on<T extends {
		[key: string]: any;
	}>(type: `${REALTIME_LISTEN_TYPES.POSTGRES_CHANGES}`, filter: RealtimePostgresChangesFilter<`${REALTIME_POSTGRES_CHANGES_LISTEN_EVENT.UPDATE}`>, callback: (payload: RealtimePostgresUpdatePayload<T>) => void): RealtimeChannel;
	on<T extends {
		[key: string]: any;
	}>(type: `${REALTIME_LISTEN_TYPES.POSTGRES_CHANGES}`, filter: RealtimePostgresChangesFilter<`${REALTIME_POSTGRES_CHANGES_LISTEN_EVENT.DELETE}`>, callback: (payload: RealtimePostgresDeletePayload<T>) => void): RealtimeChannel;
	/**
	 * @param type One of "broadcast", "presence", or "postgres_changes".
	 * @param filter Custom object specific to the Realtime feature detailing which payloads to receive.
	 * @param callback Function to be invoked when event handler is triggered.
	 */
	on(type: `${REALTIME_LISTEN_TYPES.BROADCAST}`, filter: {
		event: string;
	}, callback: (payload: {
		type: `${REALTIME_LISTEN_TYPES.BROADCAST}`;
		event: string;
		meta?: {
			replayed?: boolean;
			id: string;
		};
		[key: string]: any;
	}) => void): RealtimeChannel;
	on<T extends {
		[key: string]: any;
	}>(type: `${REALTIME_LISTEN_TYPES.BROADCAST}`, filter: {
		event: string;
	}, callback: (payload: {
		type: `${REALTIME_LISTEN_TYPES.BROADCAST}`;
		event: string;
		meta?: {
			replayed?: boolean;
			id: string;
		};
		payload: T;
	}) => void): RealtimeChannel;
	on<T extends Record<string, unknown>>(type: `${REALTIME_LISTEN_TYPES.BROADCAST}`, filter: {
		event: REALTIME_POSTGRES_CHANGES_LISTEN_EVENT.ALL;
	}, callback: (payload: {
		type: `${REALTIME_LISTEN_TYPES.BROADCAST}`;
		event: REALTIME_POSTGRES_CHANGES_LISTEN_EVENT.ALL;
		payload: RealtimeBroadcastPayload<T>;
	}) => void): RealtimeChannel;
	on<T extends {
		[key: string]: any;
	}>(type: `${REALTIME_LISTEN_TYPES.BROADCAST}`, filter: {
		event: REALTIME_POSTGRES_CHANGES_LISTEN_EVENT.INSERT;
	}, callback: (payload: {
		type: `${REALTIME_LISTEN_TYPES.BROADCAST}`;
		event: REALTIME_POSTGRES_CHANGES_LISTEN_EVENT.INSERT;
		payload: RealtimeBroadcastInsertPayload<T>;
	}) => void): RealtimeChannel;
	on<T extends {
		[key: string]: any;
	}>(type: `${REALTIME_LISTEN_TYPES.BROADCAST}`, filter: {
		event: REALTIME_POSTGRES_CHANGES_LISTEN_EVENT.UPDATE;
	}, callback: (payload: {
		type: `${REALTIME_LISTEN_TYPES.BROADCAST}`;
		event: REALTIME_POSTGRES_CHANGES_LISTEN_EVENT.UPDATE;
		payload: RealtimeBroadcastUpdatePayload<T>;
	}) => void): RealtimeChannel;
	on<T extends {
		[key: string]: any;
	}>(type: `${REALTIME_LISTEN_TYPES.BROADCAST}`, filter: {
		event: REALTIME_POSTGRES_CHANGES_LISTEN_EVENT.DELETE;
	}, callback: (payload: {
		type: `${REALTIME_LISTEN_TYPES.BROADCAST}`;
		event: REALTIME_POSTGRES_CHANGES_LISTEN_EVENT.DELETE;
		payload: RealtimeBroadcastDeletePayload<T>;
	}) => void): RealtimeChannel;
	on<T extends {
		[key: string]: any;
	}>(type: `${REALTIME_LISTEN_TYPES.SYSTEM}`, filter: {}, callback: (payload: any) => void): RealtimeChannel;
	/**
	 * Sends a broadcast message explicitly via REST API.
	 *
	 * This method always uses the REST API endpoint regardless of WebSocket connection state.
	 * Useful when you want to guarantee REST delivery or when gradually migrating from implicit REST fallback.
	 *
	 * @param event The name of the broadcast event
	 * @param payload Payload to be sent (required)
	 * @param opts Options including timeout
	 * @returns Promise resolving to object with success status, and error details if failed
	 */
	httpSend(event: string, payload: any, opts?: {
		timeout?: number;
	}): Promise<{
		success: true;
	} | {
		success: false;
		status: number;
		error: string;
	}>;
	/**
	 * Sends a message into the channel.
	 *
	 * @param args Arguments to send to channel
	 * @param args.type The type of event to send
	 * @param args.event The name of the event being sent
	 * @param args.payload Payload to be sent
	 * @param opts Options to be used during the send process
	 */
	send(args: {
		type: "broadcast" | "presence" | "postgres_changes";
		event: string;
		payload?: any;
		[key: string]: any;
	}, opts?: {
		[key: string]: any;
	}): Promise<RealtimeChannelSendResponse>;
	/**
	 * Updates the payload that will be sent the next time the channel joins (reconnects).
	 * Useful for rotating access tokens or updating config without re-creating the channel.
	 */
	updateJoinPayload(payload: {
		[key: string]: any;
	}): void;
	/**
	 * Leaves the channel.
	 *
	 * Unsubscribes from server events, and instructs channel to terminate on server.
	 * Triggers onClose() hooks.
	 *
	 * To receive leave acknowledgements, use the a `receive` hook to bind to the server ack, ie:
	 * channel.unsubscribe().receive("ok", () => alert("left!") )
	 */
	unsubscribe(timeout?: number): Promise<"ok" | "timed out" | "error">;
	/**
	 * Teardown the channel.
	 *
	 * Destroys and stops related timers.
	 */
	teardown(): void;
}
type Fetch$2 = typeof fetch;
type LogLevel = "info" | "warn" | "error";
export type RealtimeMessage = {
	topic: string;
	event: string;
	payload: any;
	ref: string;
	join_ref?: string;
};
export type RealtimeRemoveChannelResponse = "ok" | "timed out" | "error";
type HeartbeatStatus = "sent" | "ok" | "error" | "timeout" | "disconnected";
/**
 * Minimal WebSocket constructor interface that RealtimeClient can work with.
 * Supply a compatible implementation (native WebSocket, `ws`, etc) when running outside the browser.
 */
export interface WebSocketLikeConstructor {
	new (address: string | URL, subprotocols?: string | string[] | undefined): WebSocketLike;
	[key: string]: any;
}
export type RealtimeClientOptions = {
	transport?: WebSocketLikeConstructor;
	timeout?: number;
	heartbeatIntervalMs?: number;
	heartbeatCallback?: (status: HeartbeatStatus, latency?: number) => void;
	vsn?: string;
	logger?: Function;
	encode?: Function;
	decode?: Function;
	reconnectAfterMs?: Function;
	headers?: {
		[key: string]: string;
	};
	params?: {
		[key: string]: any;
	};
	log_level?: LogLevel;
	logLevel?: LogLevel;
	fetch?: Fetch$2;
	worker?: boolean;
	workerUrl?: string;
	accessToken?: () => Promise<string | null>;
};
export declare class RealtimeClient {
	accessTokenValue: string | null;
	apiKey: string | null;
	private _manuallySetToken;
	channels: RealtimeChannel[];
	endPoint: string;
	httpEndpoint: string;
	/** @deprecated headers cannot be set on websocket connections */
	headers?: {
		[key: string]: string;
	};
	params?: {
		[key: string]: string;
	};
	timeout: number;
	transport: WebSocketLikeConstructor | null;
	heartbeatIntervalMs: number;
	heartbeatTimer: ReturnType<typeof setInterval> | undefined;
	pendingHeartbeatRef: string | null;
	heartbeatCallback: (status: HeartbeatStatus, latency?: number) => void;
	ref: number;
	reconnectTimer: Timer | null;
	vsn: string;
	logger: Function;
	logLevel?: LogLevel;
	encode: Function;
	decode: Function;
	reconnectAfterMs: Function;
	conn: WebSocketLike | null;
	sendBuffer: Function[];
	serializer: Serializer;
	stateChangeCallbacks: {
		open: Function[];
		close: Function[];
		error: Function[];
		message: Function[];
	};
	fetch: Fetch$2;
	accessToken: (() => Promise<string | null>) | null;
	worker?: boolean;
	workerUrl?: string;
	workerRef?: Worker;
	private _connectionState;
	private _wasManualDisconnect;
	private _authPromise;
	private _heartbeatSentAt;
	/**
	 * Initializes the Socket.
	 *
	 * @param endPoint The string WebSocket endpoint, ie, "ws://example.com/socket", "wss://example.com", "/socket" (inherited host & protocol)
	 * @param httpEndpoint The string HTTP endpoint, ie, "https://example.com", "/" (inherited host & protocol)
	 * @param options.transport The Websocket Transport, for example WebSocket. This can be a custom implementation
	 * @param options.timeout The default timeout in milliseconds to trigger push timeouts.
	 * @param options.params The optional params to pass when connecting.
	 * @param options.headers Deprecated: headers cannot be set on websocket connections and this option will be removed in the future.
	 * @param options.heartbeatIntervalMs The millisec interval to send a heartbeat message.
	 * @param options.heartbeatCallback The optional function to handle heartbeat status and latency.
	 * @param options.logger The optional function for specialized logging, ie: logger: (kind, msg, data) => { console.log(`${kind}: ${msg}`, data) }
	 * @param options.logLevel Sets the log level for Realtime
	 * @param options.encode The function to encode outgoing messages. Defaults to JSON: (payload, callback) => callback(JSON.stringify(payload))
	 * @param options.decode The function to decode incoming messages. Defaults to Serializer's decode.
	 * @param options.reconnectAfterMs he optional function that returns the millsec reconnect interval. Defaults to stepped backoff off.
	 * @param options.worker Use Web Worker to set a side flow. Defaults to false.
	 * @param options.vsn The protocol version to use when connecting. Supported versions are "1.0.0" and "2.0.0". Defaults to "2.0.0".
	 * @example
	 * ```ts
	 * import RealtimeClient from 'velte-client'
	 *
	 * const client = new RealtimeClient('http://127.0.0.1:24000/realtime/v1', {
	 *   params: { apikey: 'public-anon-key' },
	 * })
	 * client.connect()
	 * ```
	 */
	constructor(endPoint: string, options?: RealtimeClientOptions);
	/**
	 * Connects the socket, unless already connected.
	 */
	connect(): void;
	/**
	 * Returns the URL of the websocket.
	 * @returns string The URL of the websocket.
	 */
	endpointURL(): string;
	/**
	 * Disconnects the socket.
	 *
	 * @param code A numeric status code to send on disconnect.
	 * @param reason A custom reason for the disconnect.
	 */
	disconnect(code?: number, reason?: string): void;
	/**
	 * Returns all created channels
	 */
	getChannels(): RealtimeChannel[];
	/**
	 * Unsubscribes and removes a single channel
	 * @param channel A RealtimeChannel instance
	 */
	removeChannel(channel: RealtimeChannel): Promise<RealtimeRemoveChannelResponse>;
	/**
	 * Unsubscribes and removes all channels
	 */
	removeAllChannels(): Promise<RealtimeRemoveChannelResponse[]>;
	/**
	 * Logs the message.
	 *
	 * For customized logging, `this.logger` can be overridden.
	 */
	log(kind: string, msg: string, data?: any): void;
	/**
	 * Returns the current state of the socket.
	 */
	connectionState(): CONNECTION_STATE;
	/**
	 * Returns `true` is the connection is open.
	 */
	isConnected(): boolean;
	/**
	 * Returns `true` if the connection is currently connecting.
	 */
	isConnecting(): boolean;
	/**
	 * Returns `true` if the connection is currently disconnecting.
	 */
	isDisconnecting(): boolean;
	/**
	 * Creates (or reuses) a {@link RealtimeChannel} for the provided topic.
	 *
	 * Topics are automatically prefixed with `realtime:` to match the Realtime service.
	 * If a channel with the same topic already exists it will be returned instead of creating
	 * a duplicate connection.
	 */
	channel(topic: string, params?: RealtimeChannelOptions): RealtimeChannel;
	/**
	 * Push out a message if the socket is connected.
	 *
	 * If the socket is not connected, the message gets enqueued within a local buffer, and sent out when a connection is next established.
	 */
	push(data: RealtimeMessage): void;
	/**
	 * Sets the JWT access token used for channel subscription authorization and Realtime RLS.
	 *
	 * If param is null it will use the `accessToken` callback function or the token set on the client.
	 *
	 * On callback used, it will set the value of the token internal to the client.
	 *
	 * When a token is explicitly provided, it will be preserved across channel operations
	 * (including removeChannel and resubscribe). The `accessToken` callback will not be
	 * invoked until `setAuth()` is called without arguments.
	 *
	 * @param token A JWT string to override the token set on the client.
	 *
	 * @example
	 * // Use a manual token (preserved across resubscribes, ignores accessToken callback)
	 * client.realtime.setAuth('my-custom-jwt')
	 *
	 * // Switch back to using the accessToken callback
	 * client.realtime.setAuth()
	 */
	setAuth(token?: string | null): Promise<void>;
	/**
	 * Sends a heartbeat message if the socket is connected.
	 */
	sendHeartbeat(): Promise<void>;
	/**
	 * Sets a callback that receives lifecycle events for internal heartbeat messages.
	 * Useful for instrumenting connection health (e.g. sent/ok/timeout/disconnected).
	 */
	onHeartbeat(callback: (status: HeartbeatStatus, latency?: number) => void): void;
	/**
	 * Flushes send buffer
	 */
	flushSendBuffer(): void;
	private _workerObjectUrl;
}
type AuthConfig = {
	type: "none";
} | {
	type: "bearer";
	token: string;
} | {
	type: "header";
	name: string;
	value: string;
} | {
	type: "custom";
	getHeaders: () => Record<string, string> | Promise<Record<string, string>>;
};
interface NamespaceIdentifier {
	namespace: string[];
}
interface NamespaceMetadata {
	properties: Record<string, string>;
}
interface TableIdentifier {
	namespace: string[];
	name: string;
}
type PrimitiveType = "boolean" | "int" | "long" | "float" | "double" | "string" | "timestamp" | "date" | "time" | "timestamptz" | "uuid" | "binary" | `decimal(${number},${number})` | `fixed[${number}]` | (string & {});
interface StructType {
	type: "struct";
	fields: StructField[];
}
interface ListType {
	type: "list";
	"element-id": number;
	element: IcebergType;
	"element-required": boolean;
}
interface MapType {
	type: "map";
	"key-id": number;
	key: IcebergType;
	"value-id": number;
	value: IcebergType;
	"value-required": boolean;
}
type IcebergType = PrimitiveType | StructType | ListType | MapType;
type PrimitiveTypeValue = boolean | number | string;
interface StructField {
	id: number;
	name: string;
	type: IcebergType;
	required: boolean;
	doc?: string;
	"initial-default"?: PrimitiveTypeValue;
	"write-default"?: PrimitiveTypeValue;
}
interface TableField {
	id: number;
	name: string;
	type: IcebergType;
	required: boolean;
	doc?: string;
	"initial-default"?: PrimitiveTypeValue;
	"write-default"?: PrimitiveTypeValue;
}
interface TableSchema {
	type: "struct";
	fields: TableField[];
	"schema-id"?: number;
	"identifier-field-ids"?: number[];
}
interface PartitionField {
	source_id: number;
	field_id: number;
	name: string;
	transform: string;
}
interface PartitionSpec {
	"spec-id": number;
	fields: PartitionField[];
}
interface SortField {
	source_id: number;
	transform: string;
	direction: "asc" | "desc";
	null_order: "nulls-first" | "nulls-last";
}
interface SortOrder {
	"order-id": number;
	fields: SortField[];
}
interface CreateTableRequest {
	name: string;
	schema: TableSchema;
	"partition-spec"?: PartitionSpec;
	"write-order"?: SortOrder;
	properties?: Record<string, string>;
	"stage-create"?: boolean;
}
interface UpdateTableRequest {
	schema?: TableSchema;
	"partition-spec"?: PartitionSpec;
	properties?: Record<string, string>;
}
interface DropTableRequest {
	purge?: boolean;
}
interface TableMetadata {
	name?: string;
	location: string;
	schemas: TableSchema[];
	"current-schema-id": number;
	"partition-specs": PartitionSpec[];
	"default-spec-id"?: number;
	"sort-orders": SortOrder[];
	"default-sort-order-id"?: number;
	properties: Record<string, string>;
	"metadata-location"?: string;
	"current-snapshot-id"?: number;
	snapshots?: unknown[];
	"snapshot-log"?: unknown[];
	"metadata-log"?: unknown[];
	refs?: Record<string, unknown>;
	"last-updated-ms"?: number;
	"last-column-id"?: number;
	"last-sequence-number"?: number;
	"table-uuid"?: string;
	"format-version"?: number;
	"last-partition-id"?: number;
}
interface CreateNamespaceResponse {
	namespace: string[];
	properties?: Record<string, string>;
}
interface CommitTableResponse {
	"metadata-location": string;
	metadata: TableMetadata;
}
type AccessDelegation = "vended-credentials" | "remote-signing";
interface IcebergRestCatalogOptions {
	/** Base URL of the Iceberg REST Catalog API */
	baseUrl: string;
	/** Optional catalog name prefix for multi-catalog servers */
	catalogName?: string;
	/** Authentication configuration */
	auth?: AuthConfig;
	/** Custom fetch implementation (defaults to globalThis.fetch) */
	fetch?: typeof fetch;
	/**
	 * Access delegation mechanisms to request from the server.
	 * When specified, the X-Iceberg-Access-Delegation header will be sent
	 * with supported operations (createTable, loadTable).
	 *
	 * @example ['vended-credentials']
	 * @example ['vended-credentials', 'remote-signing']
	 */
	accessDelegation?: AccessDelegation[];
}
declare class IcebergRestCatalog {
	private readonly client;
	private readonly namespaceOps;
	private readonly tableOps;
	private readonly accessDelegation?;
	/**
	 * Creates a new Iceberg REST Catalog client.
	 *
	 * @param options - Configuration options for the catalog client
	 */
	constructor(options: IcebergRestCatalogOptions);
	/**
	 * Lists all namespaces in the catalog.
	 *
	 * @param parent - Optional parent namespace to list children under
	 * @returns Array of namespace identifiers
	 *
	 * @example
	 * ```typescript
	 * // List all top-level namespaces
	 * const namespaces = await catalog.listNamespaces();
	 *
	 * // List namespaces under a parent
	 * const children = await catalog.listNamespaces({ namespace: ['analytics'] });
	 * ```
	 */
	listNamespaces(parent?: NamespaceIdentifier): Promise<NamespaceIdentifier[]>;
	/**
	 * Creates a new namespace in the catalog.
	 *
	 * @param id - Namespace identifier to create
	 * @param metadata - Optional metadata properties for the namespace
	 * @returns Response containing the created namespace and its properties
	 *
	 * @example
	 * ```typescript
	 * const response = await catalog.createNamespace(
	 *   { namespace: ['analytics'] },
	 *   { properties: { owner: 'data-team' } }
	 * );
	 * console.log(response.namespace); // ['analytics']
	 * console.log(response.properties); // { owner: 'data-team', ... }
	 * ```
	 */
	createNamespace(id: NamespaceIdentifier, metadata?: NamespaceMetadata): Promise<CreateNamespaceResponse>;
	/**
	 * Drops a namespace from the catalog.
	 *
	 * The namespace must be empty (contain no tables) before it can be dropped.
	 *
	 * @param id - Namespace identifier to drop
	 *
	 * @example
	 * ```typescript
	 * await catalog.dropNamespace({ namespace: ['analytics'] });
	 * ```
	 */
	dropNamespace(id: NamespaceIdentifier): Promise<void>;
	/**
	 * Loads metadata for a namespace.
	 *
	 * @param id - Namespace identifier to load
	 * @returns Namespace metadata including properties
	 *
	 * @example
	 * ```typescript
	 * const metadata = await catalog.loadNamespaceMetadata({ namespace: ['analytics'] });
	 * console.log(metadata.properties);
	 * ```
	 */
	loadNamespaceMetadata(id: NamespaceIdentifier): Promise<NamespaceMetadata>;
	/**
	 * Lists all tables in a namespace.
	 *
	 * @param namespace - Namespace identifier to list tables from
	 * @returns Array of table identifiers
	 *
	 * @example
	 * ```typescript
	 * const tables = await catalog.listTables({ namespace: ['analytics'] });
	 * console.log(tables); // [{ namespace: ['analytics'], name: 'events' }, ...]
	 * ```
	 */
	listTables(namespace: NamespaceIdentifier): Promise<TableIdentifier[]>;
	/**
	 * Creates a new table in the catalog.
	 *
	 * @param namespace - Namespace to create the table in
	 * @param request - Table creation request including name, schema, partition spec, etc.
	 * @returns Table metadata for the created table
	 *
	 * @example
	 * ```typescript
	 * const metadata = await catalog.createTable(
	 *   { namespace: ['analytics'] },
	 *   {
	 *     name: 'events',
	 *     schema: {
	 *       type: 'struct',
	 *       fields: [
	 *         { id: 1, name: 'id', type: 'long', required: true },
	 *         { id: 2, name: 'timestamp', type: 'timestamp', required: true }
	 *       ],
	 *       'schema-id': 0
	 *     },
	 *     'partition-spec': {
	 *       'spec-id': 0,
	 *       fields: [
	 *         { source_id: 2, field_id: 1000, name: 'ts_day', transform: 'day' }
	 *       ]
	 *     }
	 *   }
	 * );
	 * ```
	 */
	createTable(namespace: NamespaceIdentifier, request: CreateTableRequest): Promise<TableMetadata>;
	/**
	 * Updates an existing table's metadata.
	 *
	 * Can update the schema, partition spec, or properties of a table.
	 *
	 * @param id - Table identifier to update
	 * @param request - Update request with fields to modify
	 * @returns Response containing the metadata location and updated table metadata
	 *
	 * @example
	 * ```typescript
	 * const response = await catalog.updateTable(
	 *   { namespace: ['analytics'], name: 'events' },
	 *   {
	 *     properties: { 'read.split.target-size': '134217728' }
	 *   }
	 * );
	 * console.log(response['metadata-location']); // s3://...
	 * console.log(response.metadata); // TableMetadata object
	 * ```
	 */
	updateTable(id: TableIdentifier, request: UpdateTableRequest): Promise<CommitTableResponse>;
	/**
	 * Drops a table from the catalog.
	 *
	 * @param id - Table identifier to drop
	 *
	 * @example
	 * ```typescript
	 * await catalog.dropTable({ namespace: ['analytics'], name: 'events' });
	 * ```
	 */
	dropTable(id: TableIdentifier, options?: DropTableRequest): Promise<void>;
	/**
	 * Loads metadata for a table.
	 *
	 * @param id - Table identifier to load
	 * @returns Table metadata including schema, partition spec, location, etc.
	 *
	 * @example
	 * ```typescript
	 * const metadata = await catalog.loadTable({ namespace: ['analytics'], name: 'events' });
	 * console.log(metadata.schema);
	 * console.log(metadata.location);
	 * ```
	 */
	loadTable(id: TableIdentifier): Promise<TableMetadata>;
	/**
	 * Checks if a namespace exists in the catalog.
	 *
	 * @param id - Namespace identifier to check
	 * @returns True if the namespace exists, false otherwise
	 *
	 * @example
	 * ```typescript
	 * const exists = await catalog.namespaceExists({ namespace: ['analytics'] });
	 * console.log(exists); // true or false
	 * ```
	 */
	namespaceExists(id: NamespaceIdentifier): Promise<boolean>;
	/**
	 * Checks if a table exists in the catalog.
	 *
	 * @param id - Table identifier to check
	 * @returns True if the table exists, false otherwise
	 *
	 * @example
	 * ```typescript
	 * const exists = await catalog.tableExists({ namespace: ['analytics'], name: 'events' });
	 * console.log(exists); // true or false
	 * ```
	 */
	tableExists(id: TableIdentifier): Promise<boolean>;
	/**
	 * Creates a namespace if it does not exist.
	 *
	 * If the namespace already exists, returns void. If created, returns the response.
	 *
	 * @param id - Namespace identifier to create
	 * @param metadata - Optional metadata properties for the namespace
	 * @returns Response containing the created namespace and its properties, or void if it already exists
	 *
	 * @example
	 * ```typescript
	 * const response = await catalog.createNamespaceIfNotExists(
	 *   { namespace: ['analytics'] },
	 *   { properties: { owner: 'data-team' } }
	 * );
	 * if (response) {
	 *   console.log('Created:', response.namespace);
	 * } else {
	 *   console.log('Already exists');
	 * }
	 * ```
	 */
	createNamespaceIfNotExists(id: NamespaceIdentifier, metadata?: NamespaceMetadata): Promise<CreateNamespaceResponse | void>;
	/**
	 * Creates a table if it does not exist.
	 *
	 * If the table already exists, returns its metadata instead.
	 *
	 * @param namespace - Namespace to create the table in
	 * @param request - Table creation request including name, schema, partition spec, etc.
	 * @returns Table metadata for the created or existing table
	 *
	 * @example
	 * ```typescript
	 * const metadata = await catalog.createTableIfNotExists(
	 *   { namespace: ['analytics'] },
	 *   {
	 *     name: 'events',
	 *     schema: {
	 *       type: 'struct',
	 *       fields: [
	 *         { id: 1, name: 'id', type: 'long', required: true },
	 *         { id: 2, name: 'timestamp', type: 'timestamp', required: true }
	 *       ],
	 *       'schema-id': 0
	 *     }
	 *   }
	 * );
	 * ```
	 */
	createTableIfNotExists(namespace: NamespaceIdentifier, request: CreateTableRequest): Promise<TableMetadata>;
}
declare class IcebergError extends Error {
	readonly status: number;
	readonly icebergType?: string;
	readonly icebergCode?: number;
	readonly details?: unknown;
	readonly isCommitStateUnknown: boolean;
	constructor(message: string, opts: {
		status: number;
		icebergType?: string;
		icebergCode?: number;
		details?: unknown;
	});
	/**
	 * Returns true if the error is a 404 Not Found error.
	 */
	isNotFound(): boolean;
	/**
	 * Returns true if the error is a 409 Conflict error.
	 */
	isConflict(): boolean;
	/**
	 * Returns true if the error is a 419 Authentication Timeout error.
	 */
	isAuthenticationTimeout(): boolean;
}
declare class StorageError extends Error {
	protected __isStorageError: boolean;
	constructor(message: string);
}
type BucketType = "STANDARD" | "ANALYTICS";
interface Bucket {
	id: string;
	type?: BucketType;
	name: string;
	owner: string;
	file_size_limit?: number;
	allowed_mime_types?: string[];
	created_at: string;
	updated_at: string;
	public: boolean;
}
interface ListBucketOptions {
	limit?: number;
	offset?: number;
	sortColumn?: "id" | "name" | "created_at" | "updated_at";
	sortOrder?: "asc" | "desc";
	search?: string;
}
interface AnalyticBucket {
	/** Unique identifier for the bucket */
	name: string;
	/** Bucket type - always 'ANALYTICS' for analytics buckets */
	type: "ANALYTICS";
	/** Storage format used (e.g., 'iceberg') */
	format: string;
	/** ISO 8601 timestamp of bucket creation */
	created_at: string;
	/** ISO 8601 timestamp of last update */
	updated_at: string;
}
interface FileObject {
	name: string;
	bucket_id: string;
	owner: string;
	id: string;
	updated_at: string;
	created_at: string;
	/** @deprecated */
	last_accessed_at: string;
	metadata: Record<string, any>;
	buckets: Bucket;
}
interface FileObjectV2 {
	id: string;
	version: string;
	name: string;
	bucket_id: string;
	updated_at: string;
	created_at: string;
	/** @deprecated */
	last_accessed_at: string;
	size?: number;
	cache_control?: string;
	content_type?: string;
	etag?: string;
	last_modified?: string;
	metadata?: Record<string, any>;
}
interface SortBy {
	column?: string;
	order?: string;
}
interface FileOptions {
	/**
	 * The number of seconds the asset is cached in the browser and in the Velte CDN. This is set in the `Cache-Control: max-age=<seconds>` header. Defaults to 3600 seconds.
	 */
	cacheControl?: string;
	/**
	 * the `Content-Type` header value. Should be specified if using a `fileBody` that is neither `Blob` nor `File` nor `FormData`, otherwise will default to `text/plain;charset=UTF-8`.
	 */
	contentType?: string;
	/**
	 * When upsert is set to true, the file is overwritten if it exists. When set to false, an error is thrown if the object already exists. Defaults to false.
	 */
	upsert?: boolean;
	/**
	 * The duplex option is a string parameter that enables or disables duplex streaming, allowing for both reading and writing data in the same stream. It can be passed as an option to the fetch() method.
	 */
	duplex?: string;
	/**
	 * The metadata option is an object that allows you to store additional information about the file. This information can be used to filter and search for files. The metadata object can contain any key-value pairs you want to store.
	 */
	metadata?: Record<string, any>;
	/**
	 * Optionally add extra headers
	 */
	headers?: Record<string, string>;
}
interface DestinationOptions {
	destinationBucket?: string;
}
interface SearchOptions {
	/**
	 * The number of files you want to be returned.
	 * @default 100
	 */
	limit?: number;
	/**
	 * The starting position.
	 */
	offset?: number;
	/**
	 * The column to sort by. Can be any column inside a FileObject.
	 */
	sortBy?: SortBy;
	/**
	 * The search string to filter files by.
	 */
	search?: string;
}
interface SortByV2 {
	column: "name" | "updated_at" | "created_at";
	order?: "asc" | "desc";
}
interface SearchV2Options {
	/**
	 * The number of files you want to be returned.
	 * @default 1000
	 */
	limit?: number;
	/**
	 * The prefix search string to filter files by.
	 */
	prefix?: string;
	/**
	 * The cursor used for pagination. Pass the value received from nextCursor of the previous request.
	 */
	cursor?: string;
	/**
	 * Whether to emulate a hierarchical listing of objects using delimiters.
	 *
	 * - When `false` (default), all objects are listed as flat key/value pairs.
	 * - When `true`, the response groups objects by delimiter, making it appear
	 *   like a file/folder hierarchy.
	 *
	 * @default false
	 */
	with_delimiter?: boolean;
	/**
	 * The column and order to sort by
	 * @default 'name asc'
	 */
	sortBy?: SortByV2;
}
interface SearchV2Object {
	id: string;
	key: string;
	name: string;
	updated_at: string;
	created_at: string;
	metadata: Record<string, any>;
	/**
	 * @deprecated
	 */
	last_accessed_at: string;
}
type SearchV2Folder = Omit<SearchV2Object, "id" | "metadata" | "last_accessed_at">;
interface SearchV2Result {
	hasNext: boolean;
	folders: SearchV2Folder[];
	objects: SearchV2Object[];
	nextCursor?: string;
}
interface FetchParameters {
	/**
	 * Pass in an AbortController's signal to cancel the request.
	 */
	signal?: AbortSignal;
}
interface TransformOptions {
	/**
	 * The width of the image in pixels.
	 */
	width?: number;
	/**
	 * The height of the image in pixels.
	 */
	height?: number;
	/**
	 * The resize mode can be cover, contain or fill. Defaults to cover.
	 * Cover resizes the image to maintain it's aspect ratio while filling the entire width and height.
	 * Contain resizes the image to maintain it's aspect ratio while fitting the entire image within the width and height.
	 * Fill resizes the image to fill the entire width and height. If the object's aspect ratio does not match the width and height, the image will be stretched to fit.
	 */
	resize?: "cover" | "contain" | "fill";
	/**
	 * Set the quality of the returned image.
	 * A number from 20 to 100, with 100 being the highest quality.
	 * Defaults to 80
	 */
	quality?: number;
	/**
	 * Specify the format of the image requested.
	 *
	 * When using 'origin' we force the format to be the same as the original image.
	 * When this option is not passed in, images are optimized to modern image formats like Webp.
	 */
	format?: "origin";
}
type CamelCase<S extends string> = S extends `${infer P1}_${infer P2}${infer P3}` ? `${Lowercase<P1>}${Uppercase<P2>}${CamelCase<P3>}` : S;
type Camelize<T> = {
	[K in keyof T as CamelCase<Extract<K, string>>]: T[K];
};
type DownloadResult<T> = {
	data: T;
	error: null;
} | {
	data: null;
	error: StorageError;
};
declare class StreamDownloadBuilder implements PromiseLike<DownloadResult<ReadableStream>> {
	private downloadFn;
	private shouldThrowOnError;
	constructor(downloadFn: () => Promise<Response>, shouldThrowOnError: boolean);
	then<TResult1 = DownloadResult<ReadableStream>, TResult2 = never>(onfulfilled?: ((value: DownloadResult<ReadableStream>) => TResult1 | PromiseLike<TResult1>) | null, onrejected?: ((reason: any) => TResult2 | PromiseLike<TResult2>) | null): Promise<TResult1 | TResult2>;
	private execute;
}
declare class BlobDownloadBuilder implements Promise<DownloadResult<Blob>> {
	private downloadFn;
	private shouldThrowOnError;
	readonly [Symbol.toStringTag]: string;
	private promise;
	constructor(downloadFn: () => Promise<Response>, shouldThrowOnError: boolean);
	asStream(): StreamDownloadBuilder;
	then<TResult1 = DownloadResult<Blob>, TResult2 = never>(onfulfilled?: ((value: DownloadResult<Blob>) => TResult1 | PromiseLike<TResult1>) | null, onrejected?: ((reason: any) => TResult2 | PromiseLike<TResult2>) | null): Promise<TResult1 | TResult2>;
	catch<TResult = never>(onrejected?: ((reason: any) => TResult | PromiseLike<TResult>) | null): Promise<DownloadResult<Blob> | TResult>;
	finally(onfinally?: (() => void) | null): Promise<DownloadResult<Blob>>;
	private getPromise;
	private execute;
}
type FileBody = ArrayBuffer | ArrayBufferView | Blob | Buffer | File | FormData | NodeJS.ReadableStream | ReadableStream<Uint8Array> | URLSearchParams | string;
declare class StorageFileApi {
	protected url: string;
	protected headers: {
		[key: string]: string;
	};
	protected bucketId?: string;
	protected fetch: Fetch$1;
	protected shouldThrowOnError: boolean;
	constructor(url: string, headers?: {
		[key: string]: string;
	}, bucketId?: string, fetch?: Fetch$1);
	/**
	 * Enable throwing errors instead of returning them.
	 *
	 * @category File Buckets
	 */
	throwOnError(): this;
	/**
	 * Uploads a file to an existing bucket or replaces an existing file at the specified path with a new one.
	 *
	 * @param method HTTP method.
	 * @param path The relative file path. Should be of the format `folder/subfolder/filename.png`. The bucket must already exist before attempting to upload.
	 * @param fileBody The body of the file to be stored in the bucket.
	 */
	private uploadOrUpdate;
	/**
	 * Uploads a file to an existing bucket.
	 *
	 * @category File Buckets
	 * @param path The file path, including the file name. Should be of the format `folder/subfolder/filename.png`. The bucket must already exist before attempting to upload.
	 * @param fileBody The body of the file to be stored in the bucket.
	 * @param fileOptions Optional file upload options including cacheControl, contentType, upsert, and metadata.
	 * @returns Promise with response containing file path, id, and fullPath or error
	 *
	 * @example Upload file
	 * ```js
	 * const avatarFile = event.target.files[0]
	 * const { data, error } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .upload('public/avatar1.png', avatarFile, {
	 *     cacheControl: '3600',
	 *     upsert: false
	 *   })
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": {
	 *     "path": "public/avatar1.png",
	 *     "fullPath": "avatars/public/avatar1.png"
	 *   },
	 *   "error": null
	 * }
	 * ```
	 *
	 * @example Upload file using `ArrayBuffer` from base64 file data
	 * ```js
	 * import { decode } from 'base64-arraybuffer'
	 *
	 * const { data, error } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .upload('public/avatar1.png', decode('base64FileData'), {
	 *     contentType: 'image/png'
	 *   })
	 * ```
	 */
	upload(path: string, fileBody: FileBody, fileOptions?: FileOptions): Promise<{
		data: {
			id: string;
			path: string;
			fullPath: string;
		};
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * Upload a file with a token generated from `createSignedUploadUrl`.
	 *
	 * @category File Buckets
	 * @param path The file path, including the file name. Should be of the format `folder/subfolder/filename.png`. The bucket must already exist before attempting to upload.
	 * @param token The token generated from `createSignedUploadUrl`
	 * @param fileBody The body of the file to be stored in the bucket.
	 * @param fileOptions HTTP headers (cacheControl, contentType, etc.).
	 * **Note:** The `upsert` option has no effect here. To enable upsert behavior,
	 * pass `{ upsert: true }` when calling `createSignedUploadUrl()` instead.
	 * @returns Promise with response containing file path and fullPath or error
	 *
	 * @example Upload to a signed URL
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .uploadToSignedUrl('folder/cat.jpg', 'token-from-createSignedUploadUrl', file)
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": {
	 *     "path": "folder/cat.jpg",
	 *     "fullPath": "avatars/folder/cat.jpg"
	 *   },
	 *   "error": null
	 * }
	 * ```
	 */
	uploadToSignedUrl(path: string, token: string, fileBody: FileBody, fileOptions?: FileOptions): Promise<{
		data: {
			path: string;
			fullPath: any;
		};
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * Creates a signed upload URL.
	 * Signed upload URLs can be used to upload files to the bucket without further authentication.
	 * They are valid for 2 hours.
	 *
	 * @category File Buckets
	 * @param path The file path, including the current file name. For example `folder/image.png`.
	 * @param options.upsert If set to true, allows the file to be overwritten if it already exists.
	 * @returns Promise with response containing signed upload URL, token, and path or error
	 *
	 * @example Create Signed Upload URL
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .createSignedUploadUrl('folder/cat.jpg')
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": {
	 *     "signedUrl": "http://127.0.0.1:24000/storage/v1/object/upload/sign/avatars/folder/cat.jpg?token=<TOKEN>",
	 *     "path": "folder/cat.jpg",
	 *     "token": "<TOKEN>"
	 *   },
	 *   "error": null
	 * }
	 * ```
	 */
	createSignedUploadUrl(path: string, options?: {
		upsert: boolean;
	}): Promise<{
		data: {
			signedUrl: string;
			token: string;
			path: string;
		};
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * Replaces an existing file at the specified path with a new one.
	 *
	 * @category File Buckets
	 * @param path The relative file path. Should be of the format `folder/subfolder/filename.png`. The bucket must already exist before attempting to update.
	 * @param fileBody The body of the file to be stored in the bucket.
	 * @param fileOptions Optional file upload options including cacheControl, contentType, upsert, and metadata.
	 * @returns Promise with response containing file path, id, and fullPath or error
	 *
	 * @example Update file
	 * ```js
	 * const avatarFile = event.target.files[0]
	 * const { data, error } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .update('public/avatar1.png', avatarFile, {
	 *     cacheControl: '3600',
	 *     upsert: true
	 *   })
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": {
	 *     "path": "public/avatar1.png",
	 *     "fullPath": "avatars/public/avatar1.png"
	 *   },
	 *   "error": null
	 * }
	 * ```
	 *
	 * @example Update file using `ArrayBuffer` from base64 file data
	 * ```js
	 * import {decode} from 'base64-arraybuffer'
	 *
	 * const { data, error } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .update('public/avatar1.png', decode('base64FileData'), {
	 *     contentType: 'image/png'
	 *   })
	 * ```
	 */
	update(path: string, fileBody: ArrayBuffer | ArrayBufferView | Blob | Buffer | File | FormData | NodeJS.ReadableStream | ReadableStream<Uint8Array> | URLSearchParams | string, fileOptions?: FileOptions): Promise<{
		data: {
			id: string;
			path: string;
			fullPath: string;
		};
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * Moves an existing file to a new path in the same bucket.
	 *
	 * @category File Buckets
	 * @param fromPath The original file path, including the current file name. For example `folder/image.png`.
	 * @param toPath The new file path, including the new file name. For example `folder/image-new.png`.
	 * @param options The destination options.
	 * @returns Promise with response containing success message or error
	 *
	 * @example Move file
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .move('public/avatar1.png', 'private/avatar2.png')
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": {
	 *     "message": "Successfully moved"
	 *   },
	 *   "error": null
	 * }
	 * ```
	 */
	move(fromPath: string, toPath: string, options?: DestinationOptions): Promise<{
		data: {
			message: string;
		};
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * Copies an existing file to a new path in the same bucket.
	 *
	 * @category File Buckets
	 * @param fromPath The original file path, including the current file name. For example `folder/image.png`.
	 * @param toPath The new file path, including the new file name. For example `folder/image-copy.png`.
	 * @param options The destination options.
	 * @returns Promise with response containing copied file path or error
	 *
	 * @example Copy file
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .copy('public/avatar1.png', 'private/avatar2.png')
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": {
	 *     "path": "avatars/private/avatar2.png"
	 *   },
	 *   "error": null
	 * }
	 * ```
	 */
	copy(fromPath: string, toPath: string, options?: DestinationOptions): Promise<{
		data: {
			path: string;
		};
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * Creates a signed URL. Use a signed URL to share a file for a fixed amount of time.
	 *
	 * @category File Buckets
	 * @param path The file path, including the current file name. For example `folder/image.png`.
	 * @param expiresIn The number of seconds until the signed URL expires. For example, `60` for a URL which is valid for one minute.
	 * @param options.download triggers the file as a download if set to true. Set this parameter as the name of the file if you want to trigger the download with a different filename.
	 * @param options.transform Transform the asset before serving it to the client.
	 * @returns Promise with response containing signed URL or error
	 *
	 * @example Create Signed URL
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .createSignedUrl('folder/avatar1.png', 60)
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": {
	 *     "signedUrl": "http://127.0.0.1:24000/storage/v1/object/sign/avatars/folder/avatar1.png?token=<TOKEN>"
	 *   },
	 *   "error": null
	 * }
	 * ```
	 *
	 * @example Create a signed URL for an asset with transformations
	 * ```js
	 * const { data } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .createSignedUrl('folder/avatar1.png', 60, {
	 *     transform: {
	 *       width: 100,
	 *       height: 100,
	 *     }
	 *   })
	 * ```
	 *
	 * @example Create a signed URL which triggers the download of the asset
	 * ```js
	 * const { data } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .createSignedUrl('folder/avatar1.png', 60, {
	 *     download: true,
	 *   })
	 * ```
	 */
	createSignedUrl(path: string, expiresIn: number, options?: {
		download?: string | boolean;
		transform?: TransformOptions;
	}): Promise<{
		data: {
			signedUrl: string;
		};
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * Creates multiple signed URLs. Use a signed URL to share a file for a fixed amount of time.
	 *
	 * @category File Buckets
	 * @param paths The file paths to be downloaded, including the current file names. For example `['folder/image.png', 'folder2/image2.png']`.
	 * @param expiresIn The number of seconds until the signed URLs expire. For example, `60` for URLs which are valid for one minute.
	 * @param options.download triggers the file as a download if set to true. Set this parameter as the name of the file if you want to trigger the download with a different filename.
	 * @returns Promise with response containing array of objects with signedUrl, path, and error or error
	 *
	 * @example Create Signed URLs
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .createSignedUrls(['folder/avatar1.png', 'folder/avatar2.png'], 60)
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": [
	 *     {
	 *       "error": null,
	 *       "path": "folder/avatar1.png",
	 *       "signedURL": "/object/sign/avatars/folder/avatar1.png?token=<TOKEN>",
	 *       "signedUrl": "http://127.0.0.1:24000/storage/v1/object/sign/avatars/folder/avatar1.png?token=<TOKEN>"
	 *     },
	 *     {
	 *       "error": null,
	 *       "path": "folder/avatar2.png",
	 *       "signedURL": "/object/sign/avatars/folder/avatar2.png?token=<TOKEN>",
	 *       "signedUrl": "http://127.0.0.1:24000/storage/v1/object/sign/avatars/folder/avatar2.png?token=<TOKEN>"
	 *     }
	 *   ],
	 *   "error": null
	 * }
	 * ```
	 */
	createSignedUrls(paths: string[], expiresIn: number, options?: {
		download: string | boolean;
	}): Promise<{
		data: {
			error: string | null;
			path: string | null;
			signedUrl: string;
		}[];
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * Downloads a file from a private bucket. For public buckets, make a request to the URL returned from `getPublicUrl` instead.
	 *
	 * @category File Buckets
	 * @param path The full path and file name of the file to be downloaded. For example `folder/image.png`.
	 * @param options.transform Transform the asset before serving it to the client.
	 * @returns BlobDownloadBuilder instance for downloading the file
	 *
	 * @example Download file
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .download('folder/avatar1.png')
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": <BLOB>,
	 *   "error": null
	 * }
	 * ```
	 *
	 * @example Download file with transformations
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .download('folder/avatar1.png', {
	 *     transform: {
	 *       width: 100,
	 *       height: 100,
	 *       quality: 80
	 *     }
	 *   })
	 * ```
	 */
	download<Options extends {
		transform?: TransformOptions;
	}>(path: string, options?: Options): BlobDownloadBuilder;
	/**
	 * Retrieves the details of an existing file.
	 *
	 * @category File Buckets
	 * @param path The file path, including the file name. For example `folder/image.png`.
	 * @returns Promise with response containing file metadata or error
	 *
	 * @example Get file info
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .info('folder/avatar1.png')
	 * ```
	 */
	info(path: string): Promise<{
		data: Camelize<FileObjectV2>;
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * Checks the existence of a file.
	 *
	 * @category File Buckets
	 * @param path The file path, including the file name. For example `folder/image.png`.
	 * @returns Promise with response containing boolean indicating file existence or error
	 *
	 * @example Check file existence
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .exists('folder/avatar1.png')
	 * ```
	 */
	exists(path: string): Promise<{
		data: boolean;
		error: null;
	} | {
		data: boolean;
		error: StorageError;
	}>;
	/**
	 * A simple convenience function to get the URL for an asset in a public bucket. If you do not want to use this function, you can construct the public URL by concatenating the bucket URL with the path to the asset.
	 * This function does not verify if the bucket is public. If a public URL is created for a bucket which is not public, you will not be able to download the asset.
	 *
	 * @category File Buckets
	 * @param path The path and name of the file to generate the public URL for. For example `folder/image.png`.
	 * @param options.download Triggers the file as a download if set to true. Set this parameter as the name of the file if you want to trigger the download with a different filename.
	 * @param options.transform Transform the asset before serving it to the client.
	 * @returns Object with public URL
	 *
	 * @example Returns the URL for an asset in a public bucket
	 * ```js
	 * const { data } = velte
	 *   .storage
	 *   .from('public-bucket')
	 *   .getPublicUrl('folder/avatar1.png')
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": {
	 *     "publicUrl": "http://127.0.0.1:24000/storage/v1/object/public/public-bucket/folder/avatar1.png"
	 *   }
	 * }
	 * ```
	 *
	 * @example Returns the URL for an asset in a public bucket with transformations
	 * ```js
	 * const { data } = velte
	 *   .storage
	 *   .from('public-bucket')
	 *   .getPublicUrl('folder/avatar1.png', {
	 *     transform: {
	 *       width: 100,
	 *       height: 100,
	 *     }
	 *   })
	 * ```
	 *
	 * @example Returns the URL which triggers the download of an asset in a public bucket
	 * ```js
	 * const { data } = velte
	 *   .storage
	 *   .from('public-bucket')
	 *   .getPublicUrl('folder/avatar1.png', {
	 *     download: true,
	 *   })
	 * ```
	 */
	getPublicUrl(path: string, options?: {
		download?: string | boolean;
		transform?: TransformOptions;
	}): {
		data: {
			publicUrl: string;
		};
	};
	/**
	 * Deletes files within the same bucket
	 *
	 * @category File Buckets
	 * @param paths An array of files to delete, including the path and file name. For example [`'folder/image.png'`].
	 * @returns Promise with response containing array of deleted file objects or error
	 *
	 * @example Delete file
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .remove(['folder/avatar1.png'])
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": [],
	 *   "error": null
	 * }
	 * ```
	 */
	remove(paths: string[]): Promise<{
		data: FileObject[];
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * Get file metadata
	 * @param id the file id to retrieve metadata
	 */
	/**
	 * Update file metadata
	 * @param id the file id to update metadata
	 * @param meta the new file metadata
	 */
	/**
	 * Lists all the files and folders within a path of the bucket.
	 *
	 * @category File Buckets
	 * @param path The folder path.
	 * @param options Search options including limit (defaults to 100), offset, sortBy, and search
	 * @param parameters Optional fetch parameters including signal for cancellation
	 * @returns Promise with response containing array of files or error
	 *
	 * @example List files in a bucket
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .list('folder', {
	 *     limit: 100,
	 *     offset: 0,
	 *     sortBy: { column: 'name', order: 'asc' },
	 *   })
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": [
	 *     {
	 *       "name": "avatar1.png",
	 *       "id": "e668cf7f-821b-4a2f-9dce-7dfa5dd1cfd2",
	 *       "updated_at": "2024-05-22T23:06:05.580Z",
	 *       "created_at": "2024-05-22T23:04:34.443Z",
	 *       "last_accessed_at": "2024-05-22T23:04:34.443Z",
	 *       "metadata": {
	 *         "eTag": "\"c5e8c553235d9af30ef4f6e280790b92\"",
	 *         "size": 32175,
	 *         "mimetype": "image/png",
	 *         "cacheControl": "max-age=3600",
	 *         "lastModified": "2024-05-22T23:06:05.574Z",
	 *         "contentLength": 32175,
	 *         "httpStatusCode": 200
	 *       }
	 *     }
	 *   ],
	 *   "error": null
	 * }
	 * ```
	 *
	 * @example Search files in a bucket
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .from('avatars')
	 *   .list('folder', {
	 *     limit: 100,
	 *     offset: 0,
	 *     sortBy: { column: 'name', order: 'asc' },
	 *     search: 'jon'
	 *   })
	 * ```
	 */
	list(path?: string, options?: SearchOptions, parameters?: FetchParameters): Promise<{
		data: FileObject[];
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * @experimental this method signature might change in the future
	 *
	 * @category File Buckets
	 * @param options search options
	 * @param parameters
	 */
	listV2(options?: SearchV2Options, parameters?: FetchParameters): Promise<{
		data: SearchV2Result;
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	protected encodeMetadata(metadata: Record<string, any>): string;
	toBase64(data: string): string;
	private _getFinalPath;
	private _removeEmptyFolders;
	private transformOptsToQueryString;
}
declare class StorageBucketApi {
	protected url: string;
	protected headers: {
		[key: string]: string;
	};
	protected fetch: Fetch$1;
	protected shouldThrowOnError: boolean;
	constructor(url: string, headers?: {
		[key: string]: string;
	}, fetch?: Fetch$1, opts?: StorageClientOptions);
	/**
	 * Enable throwing errors instead of returning them.
	 *
	 * @category File Buckets
	 */
	throwOnError(): this;
	/**
	 * Retrieves the details of all Storage buckets within an existing project.
	 *
	 * @category File Buckets
	 * @param options Query parameters for listing buckets
	 * @param options.limit Maximum number of buckets to return
	 * @param options.offset Number of buckets to skip
	 * @param options.sortColumn Column to sort by ('id', 'name', 'created_at', 'updated_at')
	 * @param options.sortOrder Sort order ('asc' or 'desc')
	 * @param options.search Search term to filter bucket names
	 * @returns Promise with response containing array of buckets or error
	 *
	 * @example List buckets
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .listBuckets()
	 * ```
	 *
	 * @example List buckets with options
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .listBuckets({
	 *     limit: 10,
	 *     offset: 0,
	 *     sortColumn: 'created_at',
	 *     sortOrder: 'desc',
	 *     search: 'prod'
	 *   })
	 * ```
	 */
	listBuckets(options?: ListBucketOptions): Promise<{
		data: Bucket[];
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * Retrieves the details of an existing Storage bucket.
	 *
	 * @category File Buckets
	 * @param id The unique identifier of the bucket you would like to retrieve.
	 * @returns Promise with response containing bucket details or error
	 *
	 * @example Get bucket
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .getBucket('avatars')
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": {
	 *     "id": "avatars",
	 *     "name": "avatars",
	 *     "owner": "",
	 *     "public": false,
	 *     "file_size_limit": 1024,
	 *     "allowed_mime_types": [
	 *       "image/png"
	 *     ],
	 *     "created_at": "2024-05-22T22:26:05.100Z",
	 *     "updated_at": "2024-05-22T22:26:05.100Z"
	 *   },
	 *   "error": null
	 * }
	 * ```
	 */
	getBucket(id: string): Promise<{
		data: Bucket;
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * Creates a new Storage bucket
	 *
	 * @category File Buckets
	 * @param id A unique identifier for the bucket you are creating.
	 * @param options.public The visibility of the bucket. Public buckets don't require an authorization token to download objects, but still require a valid token for all other operations. By default, buckets are private.
	 * @param options.fileSizeLimit specifies the max file size in bytes that can be uploaded to this bucket.
	 * The global file size limit takes precedence over this value.
	 * The default value is null, which doesn't set a per bucket file size limit.
	 * @param options.allowedMimeTypes specifies the allowed mime types that this bucket can accept during upload.
	 * The default value is null, which allows files with all mime types to be uploaded.
	 * Each mime type specified can be a wildcard, e.g. image/*, or a specific mime type, e.g. image/png.
	 * @param options.type (private-beta) specifies the bucket type. see `BucketType` for more details.
	 *   - default bucket type is `STANDARD`
	 * @returns Promise with response containing newly created bucket name or error
	 *
	 * @example Create bucket
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .createBucket('avatars', {
	 *     public: false,
	 *     allowedMimeTypes: ['image/png'],
	 *     fileSizeLimit: 1024
	 *   })
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": {
	 *     "name": "avatars"
	 *   },
	 *   "error": null
	 * }
	 * ```
	 */
	createBucket(id: string, options?: {
		public: boolean;
		fileSizeLimit?: number | string | null;
		allowedMimeTypes?: string[] | null;
		type?: BucketType;
	}): Promise<{
		data: Pick<Bucket, "name">;
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * Updates a Storage bucket
	 *
	 * @category File Buckets
	 * @param id A unique identifier for the bucket you are updating.
	 * @param options.public The visibility of the bucket. Public buckets don't require an authorization token to download objects, but still require a valid token for all other operations.
	 * @param options.fileSizeLimit specifies the max file size in bytes that can be uploaded to this bucket.
	 * The global file size limit takes precedence over this value.
	 * The default value is null, which doesn't set a per bucket file size limit.
	 * @param options.allowedMimeTypes specifies the allowed mime types that this bucket can accept during upload.
	 * The default value is null, which allows files with all mime types to be uploaded.
	 * Each mime type specified can be a wildcard, e.g. image/*, or a specific mime type, e.g. image/png.
	 * @returns Promise with response containing success message or error
	 *
	 * @example Update bucket
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .updateBucket('avatars', {
	 *     public: false,
	 *     allowedMimeTypes: ['image/png'],
	 *     fileSizeLimit: 1024
	 *   })
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": {
	 *     "message": "Successfully updated"
	 *   },
	 *   "error": null
	 * }
	 * ```
	 */
	updateBucket(id: string, options: {
		public: boolean;
		fileSizeLimit?: number | string | null;
		allowedMimeTypes?: string[] | null;
	}): Promise<{
		data: {
			message: string;
		};
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * Removes all objects inside a single bucket.
	 *
	 * @category File Buckets
	 * @param id The unique identifier of the bucket you would like to empty.
	 * @returns Promise with success message or error
	 *
	 * @example Empty bucket
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .emptyBucket('avatars')
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": {
	 *     "message": "Successfully emptied"
	 *   },
	 *   "error": null
	 * }
	 * ```
	 */
	emptyBucket(id: string): Promise<{
		data: {
			message: string;
		};
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * Deletes an existing bucket. A bucket can't be deleted with existing objects inside it.
	 * You must first `empty()` the bucket.
	 *
	 * @category File Buckets
	 * @param id The unique identifier of the bucket you would like to delete.
	 * @returns Promise with success message or error
	 *
	 * @example Delete bucket
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .deleteBucket('avatars')
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": {
	 *     "message": "Successfully deleted"
	 *   },
	 *   "error": null
	 * }
	 * ```
	 */
	deleteBucket(id: string): Promise<{
		data: {
			message: string;
		};
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	private listBucketOptionsToQueryString;
}
type WrapAsyncMethod<T> = T extends ((...args: infer A) => Promise<infer R>) ? (...args: A) => Promise<{
	data: R;
	error: null;
} | {
	data: null;
	error: IcebergError;
}> : T;
type WrappedIcebergRestCatalog = {
	[K in keyof IcebergRestCatalog]: WrapAsyncMethod<IcebergRestCatalog[K]>;
};
declare class StorageAnalyticsClient {
	protected url: string;
	protected headers: {
		[key: string]: string;
	};
	protected fetch: Fetch$1;
	protected shouldThrowOnError: boolean;
	/**
	 * @alpha
	 *
	 * Creates a new StorageAnalyticsClient instance
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Analytics Buckets
	 * @param url - The base URL for the storage API
	 * @param headers - HTTP headers to include in requests
	 * @param fetch - Optional custom fetch implementation
	 *
	 * @example
	 * ```typescript
	 * const client = new StorageAnalyticsClient(url, headers)
	 * ```
	 */
	constructor(url: string, headers?: {
		[key: string]: string;
	}, fetch?: Fetch$1);
	/**
	 * @alpha
	 *
	 * Enable throwing errors instead of returning them in the response
	 * When enabled, failed operations will throw instead of returning { data: null, error }
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Analytics Buckets
	 * @returns This instance for method chaining
	 */
	throwOnError(): this;
	/**
	 * @alpha
	 *
	 * Creates a new analytics bucket using Iceberg tables
	 * Analytics buckets are optimized for analytical queries and data processing
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Analytics Buckets
	 * @param name A unique name for the bucket you are creating
	 * @returns Promise with response containing newly created analytics bucket or error
	 *
	 * @example Create analytics bucket
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .analytics
	 *   .createBucket('analytics-data')
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": {
	 *     "name": "analytics-data",
	 *     "type": "ANALYTICS",
	 *     "format": "iceberg",
	 *     "created_at": "2024-05-22T22:26:05.100Z",
	 *     "updated_at": "2024-05-22T22:26:05.100Z"
	 *   },
	 *   "error": null
	 * }
	 * ```
	 */
	createBucket(name: string): Promise<{
		data: AnalyticBucket;
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * @alpha
	 *
	 * Retrieves the details of all Analytics Storage buckets within an existing project
	 * Only returns buckets of type 'ANALYTICS'
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Analytics Buckets
	 * @param options Query parameters for listing buckets
	 * @param options.limit Maximum number of buckets to return
	 * @param options.offset Number of buckets to skip
	 * @param options.sortColumn Column to sort by ('name', 'created_at', 'updated_at')
	 * @param options.sortOrder Sort order ('asc' or 'desc')
	 * @param options.search Search term to filter bucket names
	 * @returns Promise with response containing array of analytics buckets or error
	 *
	 * @example List analytics buckets
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .analytics
	 *   .listBuckets({
	 *     limit: 10,
	 *     offset: 0,
	 *     sortColumn: 'created_at',
	 *     sortOrder: 'desc'
	 *   })
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": [
	 *     {
	 *       "name": "analytics-data",
	 *       "type": "ANALYTICS",
	 *       "format": "iceberg",
	 *       "created_at": "2024-05-22T22:26:05.100Z",
	 *       "updated_at": "2024-05-22T22:26:05.100Z"
	 *     }
	 *   ],
	 *   "error": null
	 * }
	 * ```
	 */
	listBuckets(options?: {
		limit?: number;
		offset?: number;
		sortColumn?: "name" | "created_at" | "updated_at";
		sortOrder?: "asc" | "desc";
		search?: string;
	}): Promise<{
		data: AnalyticBucket[];
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * @alpha
	 *
	 * Deletes an existing analytics bucket
	 * A bucket can't be deleted with existing objects inside it
	 * You must first empty the bucket before deletion
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Analytics Buckets
	 * @param bucketName The unique identifier of the bucket you would like to delete
	 * @returns Promise with response containing success message or error
	 *
	 * @example Delete analytics bucket
	 * ```js
	 * const { data, error } = await velte
	 *   .storage
	 *   .analytics
	 *   .deleteBucket('analytics-data')
	 * ```
	 *
	 * Response:
	 * ```json
	 * {
	 *   "data": {
	 *     "message": "Successfully deleted"
	 *   },
	 *   "error": null
	 * }
	 * ```
	 */
	deleteBucket(bucketName: string): Promise<{
		data: {
			message: string;
		};
		error: null;
	} | {
		data: null;
		error: StorageError;
	}>;
	/**
	 * @alpha
	 *
	 * Get an Iceberg REST Catalog client configured for a specific analytics bucket
	 * Use this to perform advanced table and namespace operations within the bucket
	 * The returned client provides full access to the Apache Iceberg REST Catalog API
	 * with the Velte `{ data, error }` pattern for consistent error handling on all operations.
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Analytics Buckets
	 * @param bucketName - The name of the analytics bucket (warehouse) to connect to
	 * @returns The wrapped Iceberg catalog client
	 * @throws {StorageError} If the bucket name is invalid
	 *
	 * @example Get catalog and create table
	 * ```js
	 * // First, create an analytics bucket
	 * const { data: bucket, error: bucketError } = await velte
	 *   .storage
	 *   .analytics
	 *   .createBucket('analytics-data')
	 *
	 * // Get the Iceberg catalog for that bucket
	 * const catalog = velte.storage.analytics.from('analytics-data')
	 *
	 * // Create a namespace
	 * const { error: nsError } = await catalog.createNamespace({ namespace: ['default'] })
	 *
	 * // Create a table with schema
	 * const { data: tableMetadata, error: tableError } = await catalog.createTable(
	 *   { namespace: ['default'] },
	 *   {
	 *     name: 'events',
	 *     schema: {
	 *       type: 'struct',
	 *       fields: [
	 *         { id: 1, name: 'id', type: 'long', required: true },
	 *         { id: 2, name: 'timestamp', type: 'timestamp', required: true },
	 *         { id: 3, name: 'user_id', type: 'string', required: false }
	 *       ],
	 *       'schema-id': 0,
	 *       'identifier-field-ids': [1]
	 *     },
	 *     'partition-spec': {
	 *       'spec-id': 0,
	 *       fields: []
	 *     },
	 *     'write-order': {
	 *       'order-id': 0,
	 *       fields: []
	 *     },
	 *     properties: {
	 *       'write.format.default': 'parquet'
	 *     }
	 *   }
	 * )
	 * ```
	 *
	 * @example List tables in namespace
	 * ```js
	 * const catalog = velte.storage.analytics.from('analytics-data')
	 *
	 * // List all tables in the default namespace
	 * const { data: tables, error: listError } = await catalog.listTables({ namespace: ['default'] })
	 * if (listError) {
	 *   if (listError.isNotFound()) {
	 *     console.log('Namespace not found')
	 *   }
	 *   return
	 * }
	 * console.log(tables) // [{ namespace: ['default'], name: 'events' }]
	 * ```
	 *
	 * @example Working with namespaces
	 * ```js
	 * const catalog = velte.storage.analytics.from('analytics-data')
	 *
	 * // List all namespaces
	 * const { data: namespaces } = await catalog.listNamespaces()
	 *
	 * // Create namespace with properties
	 * await catalog.createNamespace(
	 *   { namespace: ['production'] },
	 *   { properties: { owner: 'data-team', env: 'prod' } }
	 * )
	 * ```
	 *
	 * @example Cleanup operations
	 * ```js
	 * const catalog = velte.storage.analytics.from('analytics-data')
	 *
	 * // Drop table with purge option (removes all data)
	 * const { error: dropError } = await catalog.dropTable(
	 *   { namespace: ['default'], name: 'events' },
	 *   { purge: true }
	 * )
	 *
	 * if (dropError?.isNotFound()) {
	 *   console.log('Table does not exist')
	 * }
	 *
	 * // Drop namespace (must be empty)
	 * await catalog.dropNamespace({ namespace: ['default'] })
	 * ```
	 *
	 * @remarks
	 * This method provides a bridge between Velte's bucket management and the standard
	 * Apache Iceberg REST Catalog API. The bucket name maps to the Iceberg warehouse parameter.
	 * All authentication and configuration is handled automatically using your Velte credentials.
	 *
	 * **Error Handling**: Invalid bucket names throw immediately. All catalog
	 * operations return `{ data, error }` where errors are `IcebergError` instances from iceberg-js.
	 * Use helper methods like `error.isNotFound()` or check `error.status` for specific error handling.
	 * Use `.throwOnError()` on the analytics client if you prefer exceptions for catalog operations.
	 *
	 * **Cleanup Operations**: When using `dropTable`, the `purge: true` option permanently
	 * deletes all table data. Without it, the table is marked as deleted but data remains.
	 *
	 * **Library Dependency**: The returned catalog wraps `IcebergRestCatalog` from iceberg-js.
	 * For complete API documentation and advanced usage, refer to the
	 */
	from(bucketName: string): WrappedIcebergRestCatalog;
}
declare class StorageVectorsError extends Error {
	protected __isStorageVectorsError: boolean;
	constructor(message: string);
}
interface EncryptionConfiguration {
	kmsKeyArn?: string;
	sseType?: string;
}
interface VectorBucket {
	vectorBucketName: string;
	creationTime?: number;
	encryptionConfiguration?: EncryptionConfiguration;
}
interface MetadataConfiguration {
	nonFilterableMetadataKeys?: string[];
}
type VectorDataType = "float32";
type DistanceMetric = "cosine" | "euclidean" | "dotproduct";
interface VectorIndex {
	indexName: string;
	vectorBucketName: string;
	dataType: VectorDataType;
	dimension: number;
	distanceMetric: DistanceMetric;
	metadataConfiguration?: MetadataConfiguration;
	creationTime?: number;
}
interface VectorData {
	float32: number[];
}
type VectorMetadata = Record<string, any>;
interface VectorObject {
	key: string;
	data: VectorData;
	metadata?: VectorMetadata;
}
interface VectorMatch {
	key: string;
	data?: VectorData;
	metadata?: VectorMetadata;
	distance?: number;
}
interface ListVectorBucketsOptions {
	prefix?: string;
	maxResults?: number;
	nextToken?: string;
}
interface ListVectorBucketsResponse {
	vectorBuckets: {
		vectorBucketName: string;
	}[];
	nextToken?: string;
}
interface ListIndexesOptions {
	vectorBucketName: string;
	prefix?: string;
	maxResults?: number;
	nextToken?: string;
}
interface ListIndexesResponse {
	indexes: {
		indexName: string;
	}[];
	nextToken?: string;
}
interface GetVectorsOptions {
	vectorBucketName: string;
	indexName: string;
	keys: string[];
	returnData?: boolean;
	returnMetadata?: boolean;
}
interface GetVectorsResponse {
	vectors: VectorMatch[];
}
interface PutVectorsOptions {
	vectorBucketName: string;
	indexName: string;
	vectors: VectorObject[];
}
interface DeleteVectorsOptions {
	vectorBucketName: string;
	indexName: string;
	keys: string[];
}
interface ListVectorsOptions {
	vectorBucketName: string;
	indexName: string;
	maxResults?: number;
	nextToken?: string;
	returnData?: boolean;
	returnMetadata?: boolean;
	segmentCount?: number;
	segmentIndex?: number;
}
interface ListVectorsResponse {
	vectors: VectorMatch[];
	nextToken?: string;
}
type VectorFilter = Record<string, any>;
interface QueryVectorsOptions {
	vectorBucketName: string;
	indexName: string;
	queryVector: VectorData;
	topK?: number;
	filter?: VectorFilter;
	returnDistance?: boolean;
	returnMetadata?: boolean;
}
interface QueryVectorsResponse {
	vectors: VectorMatch[];
	distanceMetric?: DistanceMetric;
}
interface SuccessResponse<T> {
	data: T;
	error: null;
}
interface ErrorResponse {
	data: null;
	error: StorageVectorsError;
}
type ApiResponse<T> = SuccessResponse<T> | ErrorResponse;
type Fetch$3 = typeof fetch;
interface CreateIndexOptions {
	vectorBucketName: string;
	indexName: string;
	dataType: VectorDataType;
	dimension: number;
	distanceMetric: DistanceMetric;
	metadataConfiguration?: MetadataConfiguration;
}
declare class VectorIndexApi {
	protected url: string;
	protected headers: {
		[key: string]: string;
	};
	protected fetch: Fetch$3;
	protected shouldThrowOnError: boolean;
	/** Creates a new VectorIndexApi instance */
	constructor(url: string, headers?: {
		[key: string]: string;
	}, fetch?: Fetch$3);
	/** Enable throwing errors instead of returning them in the response */
	throwOnError(): this;
	/** Creates a new vector index within a bucket */
	createIndex(options: CreateIndexOptions): Promise<ApiResponse<undefined>>;
	/** Retrieves metadata for a specific vector index */
	getIndex(vectorBucketName: string, indexName: string): Promise<ApiResponse<{
		index: VectorIndex;
	}>>;
	/** Lists vector indexes within a bucket with optional filtering and pagination */
	listIndexes(options: ListIndexesOptions): Promise<ApiResponse<ListIndexesResponse>>;
	/** Deletes a vector index and all its data */
	deleteIndex(vectorBucketName: string, indexName: string): Promise<ApiResponse<undefined>>;
}
declare class VectorDataApi {
	protected url: string;
	protected headers: {
		[key: string]: string;
	};
	protected fetch: Fetch$3;
	protected shouldThrowOnError: boolean;
	/** Creates a new VectorDataApi instance */
	constructor(url: string, headers?: {
		[key: string]: string;
	}, fetch?: Fetch$3);
	/** Enable throwing errors instead of returning them in the response */
	throwOnError(): this;
	/** Inserts or updates vectors in batch (1-500 per request) */
	putVectors(options: PutVectorsOptions): Promise<ApiResponse<undefined>>;
	/** Retrieves vectors by their keys in batch */
	getVectors(options: GetVectorsOptions): Promise<ApiResponse<GetVectorsResponse>>;
	/** Lists vectors in an index with pagination */
	listVectors(options: ListVectorsOptions): Promise<ApiResponse<ListVectorsResponse>>;
	/** Queries for similar vectors using approximate nearest neighbor search */
	queryVectors(options: QueryVectorsOptions): Promise<ApiResponse<QueryVectorsResponse>>;
	/** Deletes vectors by their keys in batch (1-500 per request) */
	deleteVectors(options: DeleteVectorsOptions): Promise<ApiResponse<undefined>>;
}
declare class VectorBucketApi {
	protected url: string;
	protected headers: {
		[key: string]: string;
	};
	protected fetch: Fetch$3;
	protected shouldThrowOnError: boolean;
	/** Creates a new VectorBucketApi instance */
	constructor(url: string, headers?: {
		[key: string]: string;
	}, fetch?: Fetch$3);
	/** Enable throwing errors instead of returning them in the response */
	throwOnError(): this;
	/** Creates a new vector bucket */
	createBucket(vectorBucketName: string): Promise<ApiResponse<undefined>>;
	/** Retrieves metadata for a specific vector bucket */
	getBucket(vectorBucketName: string): Promise<ApiResponse<{
		vectorBucket: VectorBucket;
	}>>;
	/** Lists vector buckets with optional filtering and pagination */
	listBuckets(options?: ListVectorBucketsOptions): Promise<ApiResponse<ListVectorBucketsResponse>>;
	/** Deletes a vector bucket (must be empty first) */
	deleteBucket(vectorBucketName: string): Promise<ApiResponse<undefined>>;
}
interface StorageVectorsClientOptions {
	/**
	 * Custom headers to include in all requests
	 */
	headers?: {
		[key: string]: string;
	};
	/**
	 * Custom fetch implementation (optional)
	 * Useful for testing or custom request handling
	 */
	fetch?: Fetch$3;
}
declare class StorageVectorsClient extends VectorBucketApi {
	/**
	 * @alpha
	 *
	 * Creates a StorageVectorsClient that can manage buckets, indexes, and vectors.
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @param url - Base URL of the Storage Vectors REST API.
	 * @param options.headers - Optional headers (for example `Authorization`) applied to every request.
	 * @param options.fetch - Optional custom `fetch` implementation for non-browser runtimes.
	 *
	 * @example
	 * ```typescript
	 * const client = new StorageVectorsClient(url, options)
	 * ```
	 */
	constructor(url: string, options?: StorageVectorsClientOptions);
	/**
	 *
	 * @alpha
	 *
	 * Access operations for a specific vector bucket
	 * Returns a scoped client for index and vector operations within the bucket
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @param vectorBucketName - Name of the vector bucket
	 * @returns Bucket-scoped client with index and vector operations
	 *
	 * @example
	 * ```typescript
	 * const bucket = velte.storage.vectors.from('embeddings-prod')
	 * ```
	 */
	from(vectorBucketName: string): VectorBucketScope;
	/**
	 *
	 * @alpha
	 *
	 * Creates a new vector bucket
	 * Vector buckets are containers for vector indexes and their data
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @param vectorBucketName - Unique name for the vector bucket
	 * @returns Promise with empty response on success or error
	 *
	 * @example
	 * ```typescript
	 * const { data, error } = await velte
	 *   .storage
	 *   .vectors
	 *   .createBucket('embeddings-prod')
	 * ```
	 */
	createBucket(vectorBucketName: string): Promise<ApiResponse<undefined>>;
	/**
	 *
	 * @alpha
	 *
	 * Retrieves metadata for a specific vector bucket
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @param vectorBucketName - Name of the vector bucket
	 * @returns Promise with bucket metadata or error
	 *
	 * @example
	 * ```typescript
	 * const { data, error } = await velte
	 *   .storage
	 *   .vectors
	 *   .getBucket('embeddings-prod')
	 *
	 * console.log('Bucket created:', data?.vectorBucket.creationTime)
	 * ```
	 */
	getBucket(vectorBucketName: string): Promise<ApiResponse<{
		vectorBucket: VectorBucket;
	}>>;
	/**
	 *
	 * @alpha
	 *
	 * Lists all vector buckets with optional filtering and pagination
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @param options - Optional filters (prefix, maxResults, nextToken)
	 * @returns Promise with list of buckets or error
	 *
	 * @example
	 * ```typescript
	 * const { data, error } = await velte
	 *   .storage
	 *   .vectors
	 *   .listBuckets({ prefix: 'embeddings-' })
	 *
	 * data?.vectorBuckets.forEach(bucket => {
	 *   console.log(bucket.vectorBucketName)
	 * })
	 * ```
	 */
	listBuckets(options?: ListVectorBucketsOptions): Promise<ApiResponse<ListVectorBucketsResponse>>;
	/**
	 *
	 * @alpha
	 *
	 * Deletes a vector bucket (bucket must be empty)
	 * All indexes must be deleted before deleting the bucket
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @param vectorBucketName - Name of the vector bucket to delete
	 * @returns Promise with empty response on success or error
	 *
	 * @example
	 * ```typescript
	 * const { data, error } = await velte
	 *   .storage
	 *   .vectors
	 *   .deleteBucket('embeddings-old')
	 * ```
	 */
	deleteBucket(vectorBucketName: string): Promise<ApiResponse<undefined>>;
}
declare class VectorBucketScope extends VectorIndexApi {
	private vectorBucketName;
	/**
	 * @alpha
	 *
	 * Creates a helper that automatically scopes all index operations to the provided bucket.
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @example
	 * ```typescript
	 * const bucket = velte.storage.vectors.from('embeddings-prod')
	 * ```
	 */
	constructor(url: string, headers: {
		[key: string]: string;
	}, vectorBucketName: string, fetch?: Fetch$3);
	/**
	 *
	 * @alpha
	 *
	 * Creates a new vector index in this bucket
	 * Convenience method that automatically includes the bucket name
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @param options - Index configuration (vectorBucketName is automatically set)
	 * @returns Promise with empty response on success or error
	 *
	 * @example
	 * ```typescript
	 * const bucket = velte.storage.vectors.from('embeddings-prod')
	 * await bucket.createIndex({
	 *   indexName: 'documents-openai',
	 *   dataType: 'float32',
	 *   dimension: 1536,
	 *   distanceMetric: 'cosine',
	 *   metadataConfiguration: {
	 *     nonFilterableMetadataKeys: ['raw_text']
	 *   }
	 * })
	 * ```
	 */
	createIndex(options: Omit<CreateIndexOptions, "vectorBucketName">): Promise<ApiResponse<undefined>>;
	/**
	 *
	 * @alpha
	 *
	 * Lists indexes in this bucket
	 * Convenience method that automatically includes the bucket name
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @param options - Listing options (vectorBucketName is automatically set)
	 * @returns Promise with response containing indexes array and pagination token or error
	 *
	 * @example
	 * ```typescript
	 * const bucket = velte.storage.vectors.from('embeddings-prod')
	 * const { data } = await bucket.listIndexes({ prefix: 'documents-' })
	 * ```
	 */
	listIndexes(options?: Omit<ListIndexesOptions, "vectorBucketName">): Promise<ApiResponse<ListIndexesResponse>>;
	/**
	 *
	 * @alpha
	 *
	 * Retrieves metadata for a specific index in this bucket
	 * Convenience method that automatically includes the bucket name
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @param indexName - Name of the index to retrieve
	 * @returns Promise with index metadata or error
	 *
	 * @example
	 * ```typescript
	 * const bucket = velte.storage.vectors.from('embeddings-prod')
	 * const { data } = await bucket.getIndex('documents-openai')
	 * console.log('Dimension:', data?.index.dimension)
	 * ```
	 */
	getIndex(indexName: string): Promise<ApiResponse<{
		index: VectorIndex;
	}>>;
	/**
	 *
	 * @alpha
	 *
	 * Deletes an index from this bucket
	 * Convenience method that automatically includes the bucket name
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @param indexName - Name of the index to delete
	 * @returns Promise with empty response on success or error
	 *
	 * @example
	 * ```typescript
	 * const bucket = velte.storage.vectors.from('embeddings-prod')
	 * await bucket.deleteIndex('old-index')
	 * ```
	 */
	deleteIndex(indexName: string): Promise<ApiResponse<undefined>>;
	/**
	 *
	 * @alpha
	 *
	 * Access operations for a specific index within this bucket
	 * Returns a scoped client for vector data operations
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @param indexName - Name of the index
	 * @returns Index-scoped client with vector data operations
	 *
	 * @example
	 * ```typescript
	 * const index = velte.storage.vectors.from('embeddings-prod').index('documents-openai')
	 *
	 * // Insert vectors
	 * await index.putVectors({
	 *   vectors: [
	 *     { key: 'doc-1', data: { float32: [...] }, metadata: { title: 'Intro' } }
	 *   ]
	 * })
	 *
	 * // Query similar vectors
	 * const { data } = await index.queryVectors({
	 *   queryVector: { float32: [...] },
	 *   topK: 5
	 * })
	 * ```
	 */
	index(indexName: string): VectorIndexScope;
}
declare class VectorIndexScope extends VectorDataApi {
	private vectorBucketName;
	private indexName;
	/**
	 *
	 * @alpha
	 *
	 * Creates a helper that automatically scopes all vector operations to the provided bucket/index names.
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @example
	 * ```typescript
	 * const index = velte.storage.vectors.from('embeddings-prod').index('documents-openai')
	 * ```
	 */
	constructor(url: string, headers: {
		[key: string]: string;
	}, vectorBucketName: string, indexName: string, fetch?: Fetch$3);
	/**
	 *
	 * @alpha
	 *
	 * Inserts or updates vectors in this index
	 * Convenience method that automatically includes bucket and index names
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @param options - Vector insertion options (bucket and index names automatically set)
	 * @returns Promise with empty response on success or error
	 *
	 * @example
	 * ```typescript
	 * const index = velte.storage.vectors.from('embeddings-prod').index('documents-openai')
	 * await index.putVectors({
	 *   vectors: [
	 *     {
	 *       key: 'doc-1',
	 *       data: { float32: [0.1, 0.2, ...] },
	 *       metadata: { title: 'Introduction', page: 1 }
	 *     }
	 *   ]
	 * })
	 * ```
	 */
	putVectors(options: Omit<PutVectorsOptions, "vectorBucketName" | "indexName">): Promise<ApiResponse<undefined>>;
	/**
	 *
	 * @alpha
	 *
	 * Retrieves vectors by keys from this index
	 * Convenience method that automatically includes bucket and index names
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @param options - Vector retrieval options (bucket and index names automatically set)
	 * @returns Promise with response containing vectors array or error
	 *
	 * @example
	 * ```typescript
	 * const index = velte.storage.vectors.from('embeddings-prod').index('documents-openai')
	 * const { data } = await index.getVectors({
	 *   keys: ['doc-1', 'doc-2'],
	 *   returnMetadata: true
	 * })
	 * ```
	 */
	getVectors(options: Omit<GetVectorsOptions, "vectorBucketName" | "indexName">): Promise<ApiResponse<GetVectorsResponse>>;
	/**
	 *
	 * @alpha
	 *
	 * Lists vectors in this index with pagination
	 * Convenience method that automatically includes bucket and index names
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @param options - Listing options (bucket and index names automatically set)
	 * @returns Promise with response containing vectors array and pagination token or error
	 *
	 * @example
	 * ```typescript
	 * const index = velte.storage.vectors.from('embeddings-prod').index('documents-openai')
	 * const { data } = await index.listVectors({
	 *   maxResults: 500,
	 *   returnMetadata: true
	 * })
	 * ```
	 */
	listVectors(options?: Omit<ListVectorsOptions, "vectorBucketName" | "indexName">): Promise<ApiResponse<ListVectorsResponse>>;
	/**
	 *
	 * @alpha
	 *
	 * Queries for similar vectors in this index
	 * Convenience method that automatically includes bucket and index names
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @param options - Query options (bucket and index names automatically set)
	 * @returns Promise with response containing matches array of similar vectors ordered by distance or error
	 *
	 * @example
	 * ```typescript
	 * const index = velte.storage.vectors.from('embeddings-prod').index('documents-openai')
	 * const { data } = await index.queryVectors({
	 *   queryVector: { float32: [0.1, 0.2, ...] },
	 *   topK: 5,
	 *   filter: { category: 'technical' },
	 *   returnDistance: true,
	 *   returnMetadata: true
	 * })
	 * ```
	 */
	queryVectors(options: Omit<QueryVectorsOptions, "vectorBucketName" | "indexName">): Promise<ApiResponse<QueryVectorsResponse>>;
	/**
	 *
	 * @alpha
	 *
	 * Deletes vectors by keys from this index
	 * Convenience method that automatically includes bucket and index names
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @param options - Deletion options (bucket and index names automatically set)
	 * @returns Promise with empty response on success or error
	 *
	 * @example
	 * ```typescript
	 * const index = velte.storage.vectors.from('embeddings-prod').index('documents-openai')
	 * await index.deleteVectors({
	 *   keys: ['doc-1', 'doc-2', 'doc-3']
	 * })
	 * ```
	 */
	deleteVectors(options: Omit<DeleteVectorsOptions, "vectorBucketName" | "indexName">): Promise<ApiResponse<undefined>>;
}
interface StorageClientOptions {
	useNewHostname?: boolean;
}
declare class StorageClient extends StorageBucketApi {
	/**
	 * Creates a client for Storage buckets, files, analytics, and vectors.
	 *
	 * @category File Buckets
	 * @example
	 * ```ts
	 * import { StorageClient } from 'velte-client'
	 *
	 * const storage = new StorageClient('http://127.0.0.1:24000/storage/v1', {
	 *   apikey: 'public-anon-key',
	 * })
	 * const avatars = storage.from('avatars')
	 * ```
	 */
	constructor(url: string, headers?: {
		[key: string]: string;
	}, fetch?: Fetch$1, opts?: StorageClientOptions);
	/**
	 * Perform file operation in a bucket.
	 *
	 * @category File Buckets
	 * @param id The bucket id to operate on.
	 *
	 * @example
	 * ```typescript
	 * const avatars = velte.storage.from('avatars')
	 * ```
	 */
	from(id: string): StorageFileApi;
	/**
	 *
	 * @alpha
	 *
	 * Access vector storage operations.
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Vector Buckets
	 * @returns A StorageVectorsClient instance configured with the current storage settings.
	 */
	get vectors(): StorageVectorsClient;
	/**
	 *
	 * @alpha
	 *
	 * Access analytics storage operations using Iceberg tables.
	 *
	 * **Public alpha:** This API is part of a public alpha release and may not be available to your account type.
	 *
	 * @category Analytics Buckets
	 * @returns A StorageAnalyticsClient instance configured with the current storage settings.
	 */
	get analytics(): StorageAnalyticsClient;
}
type ErrorCode = "unexpected_failure" | "validation_failed" | "bad_json" | "email_exists" | "phone_exists" | "bad_jwt" | "not_admin" | "no_authorization" | "user_not_found" | "session_not_found" | "session_expired" | "refresh_token_not_found" | "refresh_token_already_used" | "flow_state_not_found" | "flow_state_expired" | "signup_disabled" | "user_banned" | "provider_email_needs_verification" | "invite_not_found" | "bad_oauth_state" | "bad_oauth_callback" | "oauth_provider_not_supported" | "unexpected_audience" | "single_identity_not_deletable" | "email_conflict_identity_not_deletable" | "identity_already_exists" | "email_provider_disabled" | "phone_provider_disabled" | "too_many_enrolled_mfa_factors" | "mfa_factor_name_conflict" | "mfa_factor_not_found" | "mfa_ip_address_mismatch" | "mfa_challenge_expired" | "mfa_verification_failed" | "mfa_verification_rejected" | "insufficient_aal" | "captcha_failed" | "saml_provider_disabled" | "manual_linking_disabled" | "sms_send_failed" | "email_not_confirmed" | "phone_not_confirmed" | "reauth_nonce_missing" | "saml_relay_state_not_found" | "saml_relay_state_expired" | "saml_idp_not_found" | "saml_assertion_no_user_id" | "saml_assertion_no_email" | "user_already_exists" | "sso_provider_not_found" | "saml_metadata_fetch_failed" | "saml_idp_already_exists" | "sso_domain_already_exists" | "saml_entity_id_mismatch" | "conflict" | "provider_disabled" | "user_sso_managed" | "reauthentication_needed" | "same_password" | "reauthentication_not_valid" | "otp_expired" | "otp_disabled" | "identity_not_found" | "weak_password" | "over_request_rate_limit" | "over_email_send_rate_limit" | "over_sms_send_rate_limit" | "bad_code_verifier" | "anonymous_provider_disabled" | "hook_timeout" | "hook_timeout_after_retry" | "hook_payload_over_size_limit" | "hook_payload_invalid_content_type" | "request_timeout" | "mfa_phone_enroll_not_enabled" | "mfa_phone_verify_not_enabled" | "mfa_totp_enroll_not_enabled" | "mfa_totp_verify_not_enabled" | "mfa_webauthn_enroll_not_enabled" | "mfa_webauthn_verify_not_enabled" | "mfa_verified_factor_exists" | "invalid_credentials" | "email_address_not_authorized" | "email_address_invalid";
/**
 * Base error thrown by Velte Auth helpers.
 *
 * @example
 * ```ts
 * import { AuthError } from 'velte-client'
 *
 * throw new AuthError('Unexpected auth error', 500, 'unexpected')
 * ```
 */
export declare class AuthError extends Error {
	/**
	 * Error code associated with the error. Most errors coming from
	 * HTTP responses will have a code, though some errors that occur
	 * before a response is received will not have one present. In that
	 * case {@link #status} will also be undefined.
	 */
	code: ErrorCode | (string & {}) | undefined;
	/** HTTP status code that caused the error. */
	status: number | undefined;
	protected __isAuthError: boolean;
	constructor(message: string, status?: number, code?: string);
}
export declare function isAuthError(error: unknown): error is AuthError;
/**
 * Error returned directly from the GoTrue REST API.
 *
 * @example
 * ```ts
 * import { AuthApiError } from 'velte-client'
 *
 * throw new AuthApiError('Invalid credentials', 400, 'invalid_credentials')
 * ```
 */
export declare class AuthApiError extends AuthError {
	status: number;
	constructor(message: string, status: number, code: string | undefined);
}
export declare function isAuthApiError(error: unknown): error is AuthApiError;
/**
 * Wraps non-standard errors so callers can inspect the root cause.
 *
 * @example
 * ```ts
 * import { AuthUnknownError } from 'velte-client'
 *
 * try {
 *   await someAuthCall()
 * } catch (err) {
 *   throw new AuthUnknownError('Auth failed', err)
 * }
 * ```
 */
export declare class AuthUnknownError extends AuthError {
	originalError: unknown;
	constructor(message: string, originalError: unknown);
}
/**
 * Flexible error class used to create named auth errors at runtime.
 *
 * @example
 * ```ts
 * import { CustomAuthError } from 'velte-client'
 *
 * throw new CustomAuthError('My custom auth error', 'MyAuthError', 400, 'custom_code')
 * ```
 */
export declare class CustomAuthError extends AuthError {
	name: string;
	status: number;
	constructor(message: string, name: string, status: number, code: string | undefined);
}
/**
 * Error thrown when an operation requires a session but none is present.
 *
 * @example
 * ```ts
 * import { AuthSessionMissingError } from 'velte-client'
 *
 * throw new AuthSessionMissingError()
 * ```
 */
export declare class AuthSessionMissingError extends CustomAuthError {
	constructor();
}
export declare function isAuthSessionMissingError(error: any): error is AuthSessionMissingError;
/**
 * Error thrown when the token response is malformed.
 *
 * @example
 * ```ts
 * import { AuthInvalidTokenResponseError } from 'velte-client'
 *
 * throw new AuthInvalidTokenResponseError()
 * ```
 */
export declare class AuthInvalidTokenResponseError extends CustomAuthError {
	constructor();
}
/**
 * Error thrown when email/password credentials are invalid.
 *
 * @example
 * ```ts
 * import { AuthInvalidCredentialsError } from 'velte-client'
 *
 * throw new AuthInvalidCredentialsError('Email or password is incorrect')
 * ```
 */
export declare class AuthInvalidCredentialsError extends CustomAuthError {
	constructor(message: string);
}
/**
 * Error thrown when implicit grant redirects contain an error.
 *
 * @example
 * ```ts
 * import { AuthImplicitGrantRedirectError } from 'velte-client'
 *
 * throw new AuthImplicitGrantRedirectError('OAuth redirect failed', {
 *   error: 'access_denied',
 *   code: 'oauth_error',
 * })
 * ```
 */
export declare class AuthImplicitGrantRedirectError extends CustomAuthError {
	details: {
		error: string;
		code: string;
	} | null;
	constructor(message: string, details?: {
		error: string;
		code: string;
	} | null);
	toJSON(): {
		name: string;
		message: string;
		status: number;
		details: {
			error: string;
			code: string;
		} | null;
	};
}
export declare function isAuthImplicitGrantRedirectError(error: any): error is AuthImplicitGrantRedirectError;
/**
 * Error thrown during PKCE code exchanges.
 *
 * @example
 * ```ts
 * import { AuthPKCEGrantCodeExchangeError } from 'velte-client'
 *
 * throw new AuthPKCEGrantCodeExchangeError('PKCE exchange failed')
 * ```
 */
export declare class AuthPKCEGrantCodeExchangeError extends CustomAuthError {
	details: {
		error: string;
		code: string;
	} | null;
	constructor(message: string, details?: {
		error: string;
		code: string;
	} | null);
	toJSON(): {
		name: string;
		message: string;
		status: number;
		details: {
			error: string;
			code: string;
		} | null;
	};
}
/**
 * Error thrown when the PKCE code verifier is not found in storage.
 * This typically happens when the auth flow was initiated in a different
 * browser, device, or the storage was cleared.
 *
 * @example
 * ```ts
 * import { AuthPKCECodeVerifierMissingError } from 'velte-client'
 *
 * throw new AuthPKCECodeVerifierMissingError()
 * ```
 */
export declare class AuthPKCECodeVerifierMissingError extends CustomAuthError {
	constructor();
}
export declare function isAuthPKCECodeVerifierMissingError(error: unknown): error is AuthPKCECodeVerifierMissingError;
/**
 * Error thrown when a transient fetch issue occurs.
 *
 * @example
 * ```ts
 * import { AuthRetryableFetchError } from 'velte-client'
 *
 * throw new AuthRetryableFetchError('Service temporarily unavailable', 503)
 * ```
 */
export declare class AuthRetryableFetchError extends CustomAuthError {
	constructor(message: string, status: number);
}
export declare function isAuthRetryableFetchError(error: unknown): error is AuthRetryableFetchError;
/**
 * This error is thrown on certain methods when the password used is deemed
 * weak. Inspect the reasons to identify what password strength rules are
 * inadequate.
 */
/**
 * Error thrown when a supplied password is considered weak.
 *
 * @example
 * ```ts
 * import { AuthWeakPasswordError } from 'velte-client'
 *
 * throw new AuthWeakPasswordError('Password too short', 400, ['min_length'])
 * ```
 */
export declare class AuthWeakPasswordError extends CustomAuthError {
	/**
	 * Reasons why the password is deemed weak.
	 */
	reasons: WeakPasswordReasons$1[];
	constructor(message: string, status: number, reasons: WeakPasswordReasons$1[]);
}
export declare function isAuthWeakPasswordError(error: unknown): error is AuthWeakPasswordError;
/**
 * Error thrown when a JWT cannot be verified or parsed.
 *
 * @example
 * ```ts
 * import { AuthInvalidJwtError } from 'velte-client'
 *
 * throw new AuthInvalidJwtError('Token signature is invalid')
 * ```
 */
export declare class AuthInvalidJwtError extends CustomAuthError {
	constructor(message: string);
}
type Hex = `0x${string}`;
type Address = Hex;
type EIP1193EventMap = {
	accountsChanged(accounts: Address[]): void;
	chainChanged(chainId: string): void;
	connect(connectInfo: {
		chainId: string;
	}): void;
	disconnect(error: {
		code: number;
		message: string;
	}): void;
	message(message: {
		type: string;
		data: unknown;
	}): void;
};
type EIP1193Events = {
	on<event extends keyof EIP1193EventMap>(event: event, listener: EIP1193EventMap[event]): void;
	removeListener<event extends keyof EIP1193EventMap>(event: event, listener: EIP1193EventMap[event]): void;
};
type EIP1193RequestFn = (args: {
	method: string;
	params?: unknown;
}) => Promise<unknown>;
type EIP1193Provider = EIP1193Events & {
	address: string;
	request: EIP1193RequestFn;
};
type SiweMessage = {
	/**
	 * The Ethereum address performing the signing.
	 */
	address: Address;
	/**
	 * The [EIP-155](https://eips.ethereum.org/EIPS/eip-155) Chain ID to which the session is bound,
	 */
	chainId: number;
	/**
	 * [RFC 3986](https://www.rfc-editor.org/rfc/rfc3986) authority that is requesting the signing.
	 */
	domain: string;
	/**
	 * Time when the signed authentication message is no longer valid.
	 */
	expirationTime?: Date | undefined;
	/**
	 * Time when the message was generated, typically the current time.
	 */
	issuedAt?: Date | undefined;
	/**
	 * A random string typically chosen by the relying party and used to prevent replay attacks.
	 */
	nonce?: string;
	/**
	 * Time when the signed authentication message will become valid.
	 */
	notBefore?: Date | undefined;
	/**
	 * A system-specific identifier that may be used to uniquely refer to the sign-in request.
	 */
	requestId?: string | undefined;
	/**
	 * A list of information or references to information the user wishes to have resolved as part of authentication by the relying party.
	 */
	resources?: string[] | undefined;
	/**
	 * [RFC 3986](https://www.rfc-editor.org/rfc/rfc3986#section-3.1) URI scheme of the origin of the request.
	 */
	scheme?: string | undefined;
	/**
	 * A human-readable ASCII assertion that the user will sign.
	 */
	statement?: string | undefined;
	/**
	 * [RFC 3986](https://www.rfc-editor.org/rfc/rfc3986) URI referring to the resource that is the subject of the signing (as in the subject of a claim).
	 */
	uri: string;
	/**
	 * The current version of the SIWE Message.
	 */
	version: "1";
};
type EthereumSignInInput = SiweMessage;
type IdentifierString = `${string}:${string}`;
type IdentifierArray = readonly IdentifierString[];
type WalletIcon = `data:image/${"svg+xml" | "webp" | "png" | "gif"};base64,${string}`;
interface WalletAccount {
	/** Address of the account, corresponding with a public key. */
	readonly address: string;
	/** Public key of the account, corresponding with a secret key to use. */
	readonly publicKey: Uint8Array;
	/**
	 * Chains supported by the account.
	 *
	 * This must be a subset of the {@link Wallet.chains | chains} of the Wallet.
	 */
	readonly chains: IdentifierArray;
	/**
	 * Feature names supported by the account.
	 *
	 * This must be a subset of the names of {@link Wallet.features | features} of the Wallet.
	 */
	readonly features: IdentifierArray;
	/** Optional user-friendly descriptive label or name for the account. This may be displayed by the app. */
	readonly label?: string;
	/** Optional user-friendly icon for the account. This may be displayed by the app. */
	readonly icon?: WalletIcon;
}
interface SolanaSignInInput {
	/**
	 * Optional EIP-4361 Domain.
	 * If not provided, the wallet must determine the Domain to include in the message.
	 */
	readonly domain?: string;
	/**
	 * Optional EIP-4361 Address.
	 * If not provided, the wallet must determine the Address to include in the message.
	 */
	readonly address?: string;
	/**
	 * Optional EIP-4361 Statement.
	 * If not provided, the wallet must not include Statement in the message.
	 */
	readonly statement?: string;
	/**
	 * Optional EIP-4361 URI.
	 * If not provided, the wallet must not include URI in the message.
	 */
	readonly uri?: string;
	/**
	 * Optional EIP-4361 Version.
	 * If not provided, the wallet must not include Version in the message.
	 */
	readonly version?: string;
	/**
	 * Optional EIP-4361 Chain ID.
	 * If not provided, the wallet must not include Chain ID in the message.
	 */
	readonly chainId?: string;
	/**
	 * Optional EIP-4361 Nonce.
	 * If not provided, the wallet must not include Nonce in the message.
	 */
	readonly nonce?: string;
	/**
	 * Optional EIP-4361 Issued At.
	 * If not provided, the wallet must not include Issued At in the message.
	 */
	readonly issuedAt?: string;
	/**
	 * Optional EIP-4361 Expiration Time.
	 * If not provided, the wallet must not include Expiration Time in the message.
	 */
	readonly expirationTime?: string;
	/**
	 * Optional EIP-4361 Not Before.
	 * If not provided, the wallet must not include Not Before in the message.
	 */
	readonly notBefore?: string;
	/**
	 * Optional EIP-4361 Request ID.
	 * If not provided, the wallet must not include Request ID in the message.
	 */
	readonly requestId?: string;
	/**
	 * Optional EIP-4361 Resources.
	 * If not provided, the wallet must not include Resources in the message.
	 */
	readonly resources?: readonly string[];
}
interface SolanaSignInOutput {
	/**
	 * Account that was signed in.
	 * The address of the account may be different from the provided input Address.
	 */
	readonly account: WalletAccount;
	/**
	 * Message bytes that were signed.
	 * The wallet may prefix or otherwise modify the message before signing it.
	 */
	readonly signedMessage: Uint8Array;
	/**
	 * Message signature produced.
	 * If the signature type is provided, the signature must be Ed25519.
	 */
	readonly signature: Uint8Array;
	/**
	 * Optional type of the message signature produced.
	 * If not provided, the signature must be Ed25519.
	 */
	readonly signatureType?: "ed25519";
}
interface PublicKeyCredentialCreationOptionsJSON$1 {
	/**
	 * Information about the Relying Party responsible for the request.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialcreationoptions-rp W3C - rp}
	 */
	rp: PublicKeyCredentialRpEntity;
	/**
	 * Information about the user account for which the credential is being created.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialcreationoptions-user W3C - user}
	 */
	user: PublicKeyCredentialUserEntityJSON$1;
	/**
	 * A server-generated challenge in base64url format.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialcreationoptions-challenge W3C - challenge}
	 */
	challenge: Base64URLString$1;
	/**
	 * Information about desired properties of the credential to be created.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialcreationoptions-pubkeycredparams W3C - pubKeyCredParams}
	 */
	pubKeyCredParams: PublicKeyCredentialParameters[];
	/**
	 * Time in milliseconds that the caller is willing to wait for the operation to complete.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialcreationoptions-timeout W3C - timeout}
	 */
	timeout?: number;
	/**
	 * Credentials that the authenticator should not create a new credential for.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialcreationoptions-excludecredentials W3C - excludeCredentials}
	 */
	excludeCredentials?: PublicKeyCredentialDescriptorJSON$1[];
	/**
	 * Criteria for authenticator selection.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialcreationoptions-authenticatorselection W3C - authenticatorSelection}
	 */
	authenticatorSelection?: AuthenticatorSelectionCriteria;
	/**
	 * Hints about what types of authenticators the user might want to use.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialcreationoptions-hints W3C - hints}
	 */
	hints?: PublicKeyCredentialHint[];
	/**
	 * How the attestation statement should be transported.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialcreationoptions-attestation W3C - attestation}
	 */
	attestation?: AttestationConveyancePreference;
	/**
	 * The attestation statement formats that the Relying Party will accept.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialcreationoptions-attestationformats W3C - attestationFormats}
	 */
	attestationFormats?: AttestationFormat[];
	/**
	 * Additional parameters requesting additional processing by the client and authenticator.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialcreationoptions-extensions W3C - extensions}
	 */
	extensions?: AuthenticationExtensionsClientInputs;
}
interface PublicKeyCredentialRequestOptionsJSON$1 {
	/**
	 * A server-generated challenge in base64url format.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialrequestoptions-challenge W3C - challenge}
	 */
	challenge: Base64URLString$1;
	/**
	 * Time in milliseconds that the caller is willing to wait for the operation to complete.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialrequestoptions-timeout W3C - timeout}
	 */
	timeout?: number;
	/**
	 * The relying party identifier claimed by the caller.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialrequestoptions-rpid W3C - rpId}
	 */
	rpId?: string;
	/**
	 * A list of credentials acceptable for authentication.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialrequestoptions-allowcredentials W3C - allowCredentials}
	 */
	allowCredentials?: PublicKeyCredentialDescriptorJSON$1[];
	/**
	 * Whether user verification should be performed by the authenticator.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialrequestoptions-userverification W3C - userVerification}
	 */
	userVerification?: UserVerificationRequirement;
	/**
	 * Hints about what types of authenticators the user might want to use.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialrequestoptions-hints W3C - hints}
	 */
	hints?: PublicKeyCredentialHint[];
	/**
	 * Additional parameters requesting additional processing by the client and authenticator.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialrequestoptions-extensions W3C - extensions}
	 */
	extensions?: AuthenticationExtensionsClientInputs;
}
interface PublicKeyCredentialDescriptorJSON$1 {
	/**
	 * The credential ID in base64url format.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialdescriptor-id W3C - id}
	 */
	id: Base64URLString$1;
	/**
	 * The type of the public key credential (always "public-key").
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialdescriptor-type W3C - type}
	 */
	type: PublicKeyCredentialType;
	/**
	 * How the authenticator communicates with clients.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialdescriptor-transports W3C - transports}
	 */
	transports?: AuthenticatorTransportFuture[];
}
interface PublicKeyCredentialUserEntityJSON$1 {
	/**
	 * A unique identifier for the user account (base64url encoded).
	 * Maximum 64 bytes. Should not contain PII.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialuserentity-id W3C - user.id}
	 */
	id: string;
	/**
	 * A human-readable identifier for the account (e.g., email, username).
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialentity-name W3C - user.name}
	 */
	name: string;
	/**
	 * A human-friendly display name for the user (e.g., "John Doe").
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialuserentity-displayname W3C - user.displayName}
	 */
	displayName: string;
}
interface PublicKeyCredentialUserEntity$1 {
	/**
	 * A unique identifier for the user account.
	 * Maximum 64 bytes. Should not contain PII.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialuserentity-id W3C - user.id}
	 */
	id: BufferSource;
	/**
	 * A human-readable identifier for the account.
	 * Typically an email, username, or phone number.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialentity-name W3C - user.name}
	 */
	name: string;
	/**
	 * A human-friendly display name for the user.
	 * Example: "John Doe"
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialuserentity-displayname W3C - user.displayName}
	 */
	displayName: string;
}
interface RegistrationCredential extends PublicKeyCredentialFuture<RegistrationResponseJSON$1> {
	response: AuthenticatorAttestationResponseFuture;
}
interface RegistrationResponseJSON$1 {
	/**
	 * The credential ID (same as rawId for JSON).
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredential-id W3C - id}
	 */
	id: Base64URLString$1;
	/**
	 * The raw credential ID in base64url format.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredential-rawid W3C - rawId}
	 */
	rawId: Base64URLString$1;
	/**
	 * The authenticator's response to the client's request to create a credential.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredential-response W3C - response}
	 */
	response: AuthenticatorAttestationResponseJSON$1;
	/**
	 * The authenticator attachment modality in effect at the time of credential creation.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredential-authenticatorattachment W3C - authenticatorAttachment}
	 */
	authenticatorAttachment?: AuthenticatorAttachment$1;
	/**
	 * The results of processing client extensions.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredential-getclientextensionresults W3C - getClientExtensionResults}
	 */
	clientExtensionResults: AuthenticationExtensionsClientOutputs;
	/**
	 * The type of the credential (always "public-key").
	 * @see {@link https://w3c.github.io/webauthn/#dom-credential-type W3C - type}
	 */
	type: PublicKeyCredentialType;
}
interface AuthenticationCredential extends PublicKeyCredentialFuture<AuthenticationResponseJSON$1> {
	response: AuthenticatorAssertionResponse;
}
interface AuthenticationResponseJSON$1 {
	/**
	 * The credential ID (same as rawId for JSON).
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredential-id W3C - id}
	 */
	id: Base64URLString$1;
	/**
	 * The raw credential ID in base64url format.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredential-rawid W3C - rawId}
	 */
	rawId: Base64URLString$1;
	/**
	 * The authenticator's response to the client's request to authenticate.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredential-response W3C - response}
	 */
	response: AuthenticatorAssertionResponseJSON$1;
	/**
	 * The authenticator attachment modality in effect at the time of authentication.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredential-authenticatorattachment W3C - authenticatorAttachment}
	 */
	authenticatorAttachment?: AuthenticatorAttachment$1;
	/**
	 * The results of processing client extensions.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredential-getclientextensionresults W3C - getClientExtensionResults}
	 */
	clientExtensionResults: AuthenticationExtensionsClientOutputs;
	/**
	 * The type of the credential (always "public-key").
	 * @see {@link https://w3c.github.io/webauthn/#dom-credential-type W3C - type}
	 */
	type: PublicKeyCredentialType;
}
interface AuthenticatorAttestationResponseJSON$1 {
	/**
	 * JSON-serialized client data passed to the authenticator.
	 * @see {@link https://w3c.github.io/webauthn/#dom-authenticatorresponse-clientdatajson W3C - clientDataJSON}
	 */
	clientDataJSON: Base64URLString$1;
	/**
	 * The attestation object in base64url format.
	 * @see {@link https://w3c.github.io/webauthn/#dom-authenticatorattestationresponse-attestationobject W3C - attestationObject}
	 */
	attestationObject: Base64URLString$1;
	/**
	 * The authenticator data contained within the attestation object.
	 * Optional in L2, but becomes required in L3. Play it safe until L3 becomes Recommendation
	 * @see {@link https://w3c.github.io/webauthn/#dom-authenticatorattestationresponse-getauthenticatordata W3C - getAuthenticatorData}
	 */
	authenticatorData?: Base64URLString$1;
	/**
	 * The transports that the authenticator supports.
	 * Optional in L2, but becomes required in L3. Play it safe until L3 becomes Recommendation
	 * @see {@link https://w3c.github.io/webauthn/#dom-authenticatorattestationresponse-gettransports W3C - getTransports}
	 */
	transports?: AuthenticatorTransportFuture[];
	/**
	 * The COSEAlgorithmIdentifier for the public key.
	 * Optional in L2, but becomes required in L3. Play it safe until L3 becomes Recommendation
	 * @see {@link https://w3c.github.io/webauthn/#dom-authenticatorattestationresponse-getpublickeyalgorithm W3C - getPublicKeyAlgorithm}
	 */
	publicKeyAlgorithm?: COSEAlgorithmIdentifier;
	/**
	 * The public key in base64url format.
	 * @see {@link https://w3c.github.io/webauthn/#dom-authenticatorattestationresponse-getpublickey W3C - getPublicKey}
	 */
	publicKey?: Base64URLString$1;
}
interface AuthenticatorAssertionResponseJSON$1 {
	/**
	 * JSON-serialized client data passed to the authenticator.
	 * @see {@link https://w3c.github.io/webauthn/#dom-authenticatorresponse-clientdatajson W3C - clientDataJSON}
	 */
	clientDataJSON: Base64URLString$1;
	/**
	 * The authenticator data returned by the authenticator.
	 * @see {@link https://w3c.github.io/webauthn/#dom-authenticatorassertionresponse-authenticatordata W3C - authenticatorData}
	 */
	authenticatorData: Base64URLString$1;
	/**
	 * The signature generated by the authenticator.
	 * @see {@link https://w3c.github.io/webauthn/#dom-authenticatorassertionresponse-signature W3C - signature}
	 */
	signature: Base64URLString$1;
	/**
	 * The user handle returned by the authenticator, if any.
	 * @see {@link https://w3c.github.io/webauthn/#dom-authenticatorassertionresponse-userhandle W3C - userHandle}
	 */
	userHandle?: Base64URLString$1;
}
type Base64URLString$1 = string;
interface AuthenticatorAttestationResponseFuture extends AuthenticatorAttestationResponse {
	/**
	 * Returns the transports that the authenticator supports.
	 * @see {@link https://w3c.github.io/webauthn/#dom-authenticatorattestationresponse-gettransports W3C - getTransports}
	 */
	getTransports(): AuthenticatorTransportFuture[];
}
type AuthenticatorTransportFuture = "ble" | "cable" | "hybrid" | "internal" | "nfc" | "smart-card" | "usb";
interface PublicKeyCredentialDescriptorFuture extends Omit<PublicKeyCredentialDescriptor, "transports"> {
	/**
	 * How the authenticator communicates with clients.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialdescriptor-transports W3C - transports}
	 */
	transports?: AuthenticatorTransportFuture[];
}
interface PublicKeyCredentialCreationOptionsFuture extends StrictOmit<PublicKeyCredentialCreationOptions, "excludeCredentials" | "user"> {
	/**
	 * Credentials that the authenticator should not create a new credential for.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialcreationoptions-excludecredentials W3C - excludeCredentials}
	 */
	excludeCredentials?: PublicKeyCredentialDescriptorFuture[];
	/**
	 * Information about the user account for which the credential is being created.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialcreationoptions-user W3C - user}
	 */
	user: PublicKeyCredentialUserEntity$1;
	/**
	 * Hints about what types of authenticators the user might want to use.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialcreationoptions-hints W3C - hints}
	 */
	hints?: PublicKeyCredentialHint[];
	/**
	 * Criteria for authenticator selection.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialcreationoptions-authenticatorselection W3C - authenticatorSelection}
	 */
	authenticatorSelection?: AuthenticatorSelectionCriteria;
	/**
	 * Information about desired properties of the credential to be created.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialcreationoptions-pubkeycredparams W3C - pubKeyCredParams}
	 */
	pubKeyCredParams: PublicKeyCredentialParameters[];
	/**
	 * Information about the Relying Party responsible for the request.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialcreationoptions-rp W3C - rp}
	 */
	rp: PublicKeyCredentialRpEntity;
}
interface PublicKeyCredentialRequestOptionsFuture extends StrictOmit<PublicKeyCredentialRequestOptions, "allowCredentials"> {
	/**
	 * A list of credentials acceptable for authentication.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialrequestoptions-allowcredentials W3C - allowCredentials}
	 */
	allowCredentials?: PublicKeyCredentialDescriptorFuture[];
	/**
	 * Hints about what types of authenticators the user might want to use.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialrequestoptions-hints W3C - hints}
	 */
	hints?: PublicKeyCredentialHint[];
	/**
	 * The attestation conveyance preference for the authentication ceremony.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredentialcreationoptions-attestation W3C - attestation}
	 */
	attestation?: AttestationConveyancePreference;
}
type PublicKeyCredentialJSON = RegistrationResponseJSON$1 | AuthenticationResponseJSON$1;
interface PublicKeyCredentialFuture<T extends PublicKeyCredentialJSON = PublicKeyCredentialJSON> extends Omit<PublicKeyCredential, "toJSON"> {
	/**
	 * The type of the credential (always "public-key").
	 * @see {@link https://w3c.github.io/webauthn/#dom-credential-type W3C - type}
	 */
	type: PublicKeyCredentialType;
	/**
	 * Checks if conditional mediation is available.
	 * @see {@link https://github.com/w3c/webauthn/issues/1745 GitHub - Conditional Mediation}
	 */
	isConditionalMediationAvailable?(): Promise<boolean>;
	/**
	 * Parses JSON to create PublicKeyCredentialCreationOptions.
	 * @see {@link https://w3c.github.io/webauthn/#sctn-parseCreationOptionsFromJSON W3C - parseCreationOptionsFromJSON}
	 */
	parseCreationOptionsFromJSON(options: PublicKeyCredentialCreationOptionsJSON$1): PublicKeyCredentialCreationOptionsFuture;
	/**
	 * Parses JSON to create PublicKeyCredentialRequestOptions.
	 * @see {@link https://w3c.github.io/webauthn/#sctn-parseRequestOptionsFromJSON W3C - parseRequestOptionsFromJSON}
	 */
	parseRequestOptionsFromJSON(options: PublicKeyCredentialRequestOptionsJSON$1): PublicKeyCredentialRequestOptionsFuture;
	/**
	 * Serializes the credential to JSON format.
	 * @see {@link https://w3c.github.io/webauthn/#dom-publickeycredential-tojson W3C - toJSON}
	 */
	toJSON(): T;
}
type PublicKeyCredentialHint = "hybrid" | "security-key" | "client-device";
type AttestationFormat = "fido-u2f" | "packed" | "android-safetynet" | "android-key" | "tpm" | "apple" | "none";
type AuthenticatorAttachment$1 = "cross-platform" | "platform";
declare class Deferred<T = any> {
	static promiseConstructor: PromiseConstructor;
	readonly promise: PromiseLike<T>;
	readonly resolve: (value?: T | PromiseLike<T>) => void;
	readonly reject: (reason?: any) => any;
	constructor();
}
export declare class GoTrueClient {
	private static nextInstanceID;
	private instanceID;
	/**
	 * Namespace for the GoTrue admin methods.
	 * These methods should only be used in a trusted server-side environment.
	 */
	admin: GoTrueAdminApi;
	/**
	 * Namespace for the MFA methods.
	 */
	mfa: GoTrueMFAApi;
	/**
	 * Namespace for the OAuth 2.1 authorization server methods.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 * Used to implement the authorization code flow on the consent page.
	 */
	oauth: AuthOAuthServerApi;
	/**
	 * The storage key used to identify the values saved in localStorage
	 */
	protected storageKey: string;
	protected flowType: AuthFlowType;
	/**
	 * The JWKS used for verifying asymmetric JWTs
	 */
	protected get jwks(): {
		keys: JWK[];
	};
	protected set jwks(value: {
		keys: JWK[];
	});
	protected get jwks_cached_at(): number;
	protected set jwks_cached_at(value: number);
	protected autoRefreshToken: boolean;
	protected persistSession: boolean;
	protected storage: SupportedStorage;
	/**
	 * @experimental
	 */
	protected userStorage: SupportedStorage | null;
	protected memoryStorage: {
		[key: string]: string;
	} | null;
	protected stateChangeEmitters: Map<string | symbol, Subscription>;
	protected autoRefreshTicker: ReturnType<typeof setInterval> | null;
	protected autoRefreshTickTimeout: ReturnType<typeof setTimeout> | null;
	protected visibilityChangedCallback: (() => Promise<any>) | null;
	protected refreshingDeferred: Deferred<CallRefreshTokenResult> | null;
	/**
	 * Keeps track of the async client initialization.
	 * When null or not yet resolved the auth state is `unknown`
	 * Once resolved the auth state is known and it's safe to call any further client methods.
	 * Keep extra care to never reject or throw uncaught errors
	 */
	protected initializePromise: Promise<InitializeResult> | null;
	protected detectSessionInUrl: boolean | ((url: URL, params: {
		[parameter: string]: string;
	}) => boolean);
	protected url: string;
	protected headers: {
		[key: string]: string;
	};
	protected hasCustomAuthorizationHeader: boolean;
	protected suppressGetSessionWarning: boolean;
	protected fetch: Fetch$4;
	protected lock: LockFunc;
	protected lockAcquired: boolean;
	protected pendingInLock: Promise<any>[];
	protected throwOnError: boolean;
	protected lockAcquireTimeout: number;
	/**
	 * Used to broadcast state change events to other tabs listening.
	 */
	protected broadcastChannel: BroadcastChannel | null;
	protected logDebugMessages: boolean;
	protected logger: (message: string, ...args: any[]) => void;
	/**
	 * Create a new client for use in the browser.
	 *
	 * @example
	 * ```ts
	 * import { GoTrueClient } from 'velte-client'
	 *
	 * const auth = new GoTrueClient({
	 *   url: 'http://127.0.0.1:24000/auth/v1',
	 *   headers: { apikey: 'public-anon-key' },
	 *   storageKey: 'supabase-auth',
	 * })
	 * ```
	 */
	constructor(options: GoTrueClientOptions);
	/**
	 * Returns whether error throwing mode is enabled for this client.
	 */
	isThrowOnErrorEnabled(): boolean;
	/**
	 * Centralizes return handling with optional error throwing. When `throwOnError` is enabled
	 * and the provided result contains a non-nullish error, the error is thrown instead of
	 * being returned. This ensures consistent behavior across all public API methods.
	 */
	private _returnResult;
	private _logPrefix;
	private _debug;
	/**
	 * Initializes the client session either from the url or from storage.
	 * This method is automatically called when instantiating the client, but should also be called
	 * manually when checking for an error from an auth redirect (oauth, magiclink, password recovery, etc).
	 */
	initialize(): Promise<InitializeResult>;
	/**
	 * IMPORTANT:
	 * 1. Never throw in this method, as it is called from the constructor
	 * 2. Never return a session from this method as it would be cached over
	 *    the whole lifetime of the client
	 */
	private _initialize;
	/**
	 * Creates a new anonymous user.
	 *
	 * @returns A session where the is_anonymous claim in the access token JWT set to true
	 */
	signInAnonymously(credentials?: SignInAnonymouslyCredentials): Promise<AuthResponse>;
	/**
	 * Creates a new user.
	 *
	 * Be aware that if a user account exists in the system you may get back an
	 * error message that attempts to hide this information from the user.
	 * This method has support for PKCE via email signups. The PKCE flow cannot be used when autoconfirm is enabled.
	 *
	 * @returns A logged-in session if the server has "autoconfirm" ON
	 * @returns A user if the server has "autoconfirm" OFF
	 */
	signUp(credentials: SignUpWithPasswordCredentials): Promise<AuthResponse>;
	/**
	 * Log in an existing user with an email and password or phone and password.
	 *
	 * Be aware that you may get back an error message that will not distinguish
	 * between the cases where the account does not exist or that the
	 * email/phone and password combination is wrong or that the account can only
	 * be accessed via social login.
	 */
	signInWithPassword(credentials: SignInWithPasswordCredentials): Promise<AuthTokenResponsePassword>;
	/**
	 * Log in an existing user via a third-party provider.
	 * This method supports the PKCE flow.
	 */
	signInWithOAuth(credentials: SignInWithOAuthCredentials): Promise<OAuthResponse>;
	/**
	 * Log in an existing user by exchanging an Auth Code issued during the PKCE flow.
	 */
	exchangeCodeForSession(authCode: string): Promise<AuthTokenResponse>;
	/**
	 * Signs in a user by verifying a message signed by the user's private key.
	 * Supports Ethereum (via Sign-In-With-Ethereum) & Solana (Sign-In-With-Solana) standards,
	 * both of which derive from the EIP-4361 standard
	 * With slight variation on Solana's side.
	 * @reference https://eips.ethereum.org/EIPS/eip-4361
	 */
	signInWithWeb3(credentials: Web3Credentials): Promise<{
		data: {
			session: Session;
			user: User;
		};
		error: null;
	} | {
		data: {
			session: null;
			user: null;
		};
		error: AuthError;
	}>;
	private signInWithEthereum;
	private signInWithSolana;
	private _exchangeCodeForSession;
	/**
	 * Allows signing in with an OIDC ID token. The authentication provider used
	 * should be enabled and configured.
	 */
	signInWithIdToken(credentials: SignInWithIdTokenCredentials): Promise<AuthTokenResponse>;
	/**
	 * Log in a user using magiclink or a one-time password (OTP).
	 *
	 * If the `{{ .ConfirmationURL }}` variable is specified in the email template, a magiclink will be sent.
	 * If the `{{ .Token }}` variable is specified in the email template, an OTP will be sent.
	 * If you're using phone sign-ins, only an OTP will be sent. You won't be able to send a magiclink for phone sign-ins.
	 *
	 * Be aware that you may get back an error message that will not distinguish
	 * between the cases where the account does not exist or, that the account
	 * can only be accessed via social login.
	 *
	 * Do note that you will need to configure a Whatsapp sender on Twilio
	 * if you are using phone sign in with the 'whatsapp' channel. The whatsapp
	 * channel is not supported on other providers
	 * at this time.
	 * This method supports PKCE when an email is passed.
	 */
	signInWithOtp(credentials: SignInWithPasswordlessCredentials): Promise<AuthOtpResponse>;
	/**
	 * Log in a user given a User supplied OTP or TokenHash received through mobile or email.
	 */
	verifyOtp(params: VerifyOtpParams): Promise<AuthResponse>;
	/**
	 * Attempts a single-sign on using an enterprise Identity Provider. A
	 * successful SSO attempt will redirect the current page to the identity
	 * provider authorization page. The redirect URL is implementation and SSO
	 * protocol specific.
	 *
	 * You can use it by providing a SSO domain. Typically you can extract this
	 * domain by asking users for their email address. If this domain is
	 * registered on the Auth instance the redirect will use that organization's
	 * currently active SSO Identity Provider for the login.
	 *
	 * If you have built an organization-specific login page, you can use the
	 * organization's SSO Identity Provider UUID directly instead.
	 */
	signInWithSSO(params: SignInWithSSO): Promise<SSOResponse>;
	/**
	 * Sends a reauthentication OTP to the user's email or phone number.
	 * Requires the user to be signed-in.
	 */
	reauthenticate(): Promise<AuthResponse>;
	private _reauthenticate;
	/**
	 * Resends an existing signup confirmation email, email change email, SMS OTP or phone change OTP.
	 */
	resend(credentials: ResendParams): Promise<AuthOtpResponse>;
	/**
	 * Returns the session, refreshing it if necessary.
	 *
	 * The session returned can be null if the session is not detected which can happen in the event a user is not signed-in or has logged out.
	 *
	 * **IMPORTANT:** This method loads values directly from the storage attached
	 * to the client. If that storage is based on request cookies for example,
	 * the values in it may not be authentic and therefore it's strongly advised
	 * against using this method and its results in such circumstances. A warning
	 * will be emitted if this is detected. Use {@link #getUser()} instead.
	 */
	getSession(): Promise<{
		data: {
			session: Session;
		};
		error: null;
	} | {
		data: {
			session: null;
		};
		error: AuthError;
	} | {
		data: {
			session: null;
		};
		error: null;
	}>;
	/**
	 * Acquires a global lock based on the storage key.
	 */
	private _acquireLock;
	/**
	 * Use instead of {@link #getSession} inside the library. It is
	 * semantically usually what you want, as getting a session involves some
	 * processing afterwards that requires only one client operating on the
	 * session at once across multiple tabs or processes.
	 */
	private _useSession;
	/**
	 * NEVER USE DIRECTLY!
	 *
	 * Always use {@link #_useSession}.
	 */
	private __loadSession;
	/**
	 * Gets the current user details if there is an existing session. This method
	 * performs a network request to the Velte Auth server, so the returned
	 * value is authentic and can be used to base authorization rules on.
	 *
	 * @param jwt Takes in an optional access token JWT. If no JWT is provided, the JWT from the current session is used.
	 */
	getUser(jwt?: string): Promise<UserResponse>;
	private _getUser;
	/**
	 * Updates user data for a logged in user.
	 */
	updateUser(attributes: UserAttributes, options?: {
		emailRedirectTo?: string | undefined;
	}): Promise<UserResponse>;
	protected _updateUser(attributes: UserAttributes, options?: {
		emailRedirectTo?: string | undefined;
	}): Promise<UserResponse>;
	/**
	 * Sets the session data from the current session. If the current session is expired, setSession will take care of refreshing it to obtain a new session.
	 * If the refresh token or access token in the current session is invalid, an error will be thrown.
	 * @param currentSession The current session that minimally contains an access token and refresh token.
	 */
	setSession(currentSession: {
		access_token: string;
		refresh_token: string;
	}): Promise<AuthResponse>;
	protected _setSession(currentSession: {
		access_token: string;
		refresh_token: string;
	}): Promise<AuthResponse>;
	/**
	 * Returns a new session, regardless of expiry status.
	 * Takes in an optional current session. If not passed in, then refreshSession() will attempt to retrieve it from getSession().
	 * If the current session's refresh token is invalid, an error will be thrown.
	 * @param currentSession The current session. If passed in, it must contain a refresh token.
	 */
	refreshSession(currentSession?: {
		refresh_token: string;
	}): Promise<AuthResponse>;
	protected _refreshSession(currentSession?: {
		refresh_token: string;
	}): Promise<AuthResponse>;
	/**
	 * Gets the session data from a URL string
	 */
	private _getSessionFromURL;
	/**
	 * Checks if the current URL contains parameters given by an implicit oauth grant flow (https://www.rfc-editor.org/rfc/rfc6749.html#section-4.2)
	 *
	 * If `detectSessionInUrl` is a function, it will be called with the URL and params to determine
	 * if the URL should be processed as a Velte auth callback. This allows users to exclude
	 * URLs from other OAuth providers (e.g., Facebook Login) that also return access_token in the fragment.
	 */
	private _isImplicitGrantCallback;
	/**
	 * Checks if the current URL and backing storage contain parameters given by a PKCE flow
	 */
	private _isPKCECallback;
	/**
	 * Inside a browser context, `signOut()` will remove the logged in user from the browser session and log them out - removing all items from localstorage and then trigger a `"SIGNED_OUT"` event.
	 *
	 * For server-side management, you can revoke all refresh tokens for a user by passing a user's JWT through to `auth.api.signOut(JWT: string)`.
	 * There is no way to revoke a user's access token jwt until it expires. It is recommended to set a shorter expiry on the jwt for this reason.
	 *
	 * If using `others` scope, no `SIGNED_OUT` event is fired!
	 */
	signOut(options?: SignOut): Promise<{
		error: AuthError | null;
	}>;
	protected _signOut({ scope }?: SignOut): Promise<{
		error: AuthError | null;
	}>;
	/**
	 * Receive a notification every time an auth event happens.
	 * Safe to use without an async function as callback.
	 *
	 * @param callback A callback function to be invoked when an auth event happens.
	 */
	onAuthStateChange(callback: (event: AuthChangeEvent, session: Session | null) => void): {
		data: {
			subscription: Subscription;
		};
	};
	/**
	 * Avoid using an async function inside `onAuthStateChange` as you might end
	 * up with a deadlock. The callback function runs inside an exclusive lock,
	 * so calling other Velte Client APIs that also try to acquire the
	 * exclusive lock, might cause a deadlock. This behavior is observable across
	 * tabs. In the next major library version, this behavior will not be supported.
	 *
	 * Receive a notification every time an auth event happens.
	 *
	 * @param callback A callback function to be invoked when an auth event happens.
	 * @deprecated Due to the possibility of deadlocks with async functions as callbacks, use the version without an async function.
	 */
	onAuthStateChange(callback: (event: AuthChangeEvent, session: Session | null) => Promise<void>): {
		data: {
			subscription: Subscription;
		};
	};
	private _emitInitialSession;
	/**
	 * Sends a password reset request to an email address. This method supports the PKCE flow.
	 *
	 * @param email The email address of the user.
	 * @param options.redirectTo The URL to send the user to after they click the password reset link.
	 * @param options.captchaToken Verification token received when the user completes the captcha on the site.
	 */
	resetPasswordForEmail(email: string, options?: {
		redirectTo?: string;
		captchaToken?: string;
	}): Promise<{
		data: {};
		error: null;
	} | {
		data: null;
		error: AuthError;
	}>;
	/**
	 * Gets all the identities linked to a user.
	 */
	getUserIdentities(): Promise<{
		data: {
			identities: UserIdentity[];
		};
		error: null;
	} | {
		data: null;
		error: AuthError;
	}>;
	/**
	 * Links an oauth identity to an existing user.
	 * This method supports the PKCE flow.
	 */
	linkIdentity(credentials: SignInWithOAuthCredentials): Promise<OAuthResponse>;
	/**
	 * Links an OIDC identity to an existing user.
	 */
	linkIdentity(credentials: SignInWithIdTokenCredentials): Promise<AuthTokenResponse>;
	private linkIdentityOAuth;
	private linkIdentityIdToken;
	/**
	 * Unlinks an identity from a user by deleting it. The user will no longer be able to sign in with that identity once it's unlinked.
	 */
	unlinkIdentity(identity: UserIdentity): Promise<{
		data: {};
		error: null;
	} | {
		data: null;
		error: AuthError;
	}>;
	/**
	 * Generates a new JWT.
	 * @param refreshToken A valid refresh token that was returned on login.
	 */
	private _refreshAccessToken;
	private _isValidSession;
	private _handleProviderSignIn;
	/**
	 * Recovers the session from LocalStorage and refreshes the token
	 * Note: this method is async to accommodate for AsyncStorage e.g. in React native.
	 */
	private _recoverAndRefresh;
	private _callRefreshToken;
	private _notifyAllSubscribers;
	/**
	 * set currentSession and currentUser
	 * process to _startAutoRefreshToken if possible
	 */
	private _saveSession;
	private _removeSession;
	/**
	 * Removes any registered visibilitychange callback.
	 *
	 * {@see #startAutoRefresh}
	 * {@see #stopAutoRefresh}
	 */
	private _removeVisibilityChangedCallback;
	/**
	 * This is the private implementation of {@link #startAutoRefresh}. Use this
	 * within the library.
	 */
	private _startAutoRefresh;
	/**
	 * This is the private implementation of {@link #stopAutoRefresh}. Use this
	 * within the library.
	 */
	private _stopAutoRefresh;
	/**
	 * Starts an auto-refresh process in the background. The session is checked
	 * every few seconds. Close to the time of expiration a process is started to
	 * refresh the session. If refreshing fails it will be retried for as long as
	 * necessary.
	 *
	 * If you set the {@link GoTrueClientOptions#autoRefreshToken} you don't need
	 * to call this function, it will be called for you.
	 *
	 * On browsers the refresh process works only when the tab/window is in the
	 * foreground to conserve resources as well as prevent race conditions and
	 * flooding auth with requests. If you call this method any managed
	 * visibility change callback will be removed and you must manage visibility
	 * changes on your own.
	 *
	 * On non-browser platforms the refresh process works *continuously* in the
	 * background, which may not be desirable. You should hook into your
	 * platform's foreground indication mechanism and call these methods
	 * appropriately to conserve resources.
	 *
	 * {@see #stopAutoRefresh}
	 */
	startAutoRefresh(): Promise<void>;
	/**
	 * Stops an active auto refresh process running in the background (if any).
	 *
	 * If you call this method any managed visibility change callback will be
	 * removed and you must manage visibility changes on your own.
	 *
	 * See {@link #startAutoRefresh} for more details.
	 */
	stopAutoRefresh(): Promise<void>;
	/**
	 * Runs the auto refresh token tick.
	 */
	private _autoRefreshTokenTick;
	/**
	 * Registers callbacks on the browser / platform, which in-turn run
	 * algorithms when the browser window/tab are in foreground. On non-browser
	 * platforms it assumes always foreground.
	 */
	private _handleVisibilityChange;
	/**
	 * Callback registered with `window.addEventListener('visibilitychange')`.
	 */
	private _onVisibilityChanged;
	/**
	 * Generates the relevant login URL for a third-party provider.
	 * @param options.redirectTo A URL or mobile address to send the user to after they are confirmed.
	 * @param options.scopes A space-separated list of scopes granted to the OAuth application.
	 * @param options.queryParams An object of key-value pairs containing query parameters granted to the OAuth application.
	 */
	private _getUrlForProvider;
	private _unenroll;
	/**
	 * {@see GoTrueMFAApi#enroll}
	 */
	private _enroll;
	/**
	 * {@see GoTrueMFAApi#verify}
	 */
	private _verify;
	/**
	 * {@see GoTrueMFAApi#challenge}
	 */
	private _challenge;
	/**
	 * {@see GoTrueMFAApi#challengeAndVerify}
	 */
	private _challengeAndVerify;
	/**
	 * {@see GoTrueMFAApi#listFactors}
	 */
	private _listFactors;
	/**
	 * {@see GoTrueMFAApi#getAuthenticatorAssuranceLevel}
	 */
	private _getAuthenticatorAssuranceLevel;
	/**
	 * Retrieves details about an OAuth authorization request.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 *
	 * Returns authorization details including client info, scopes, and user information.
	 * If the API returns a redirect_uri, it means consent was already given - the caller
	 * should handle the redirect manually if needed.
	 */
	private _getAuthorizationDetails;
	/**
	 * Approves an OAuth authorization request.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 */
	private _approveAuthorization;
	/**
	 * Denies an OAuth authorization request.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 */
	private _denyAuthorization;
	/**
	 * Lists all OAuth grants that the authenticated user has authorized.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 */
	private _listOAuthGrants;
	/**
	 * Revokes a user's OAuth grant for a specific client.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 */
	private _revokeOAuthGrant;
	private fetchJwk;
	/**
	 * Extracts the JWT claims present in the access token by first verifying the
	 * JWT against the server's JSON Web Key Set endpoint
	 * `/.well-known/jwks.json` which is often cached, resulting in significantly
	 * faster responses. Prefer this method over {@link #getUser} which always
	 * sends a request to the Auth server for each JWT.
	 *
	 * If the project is not using an asymmetric JWT signing key (like ECC or
	 * RSA) it always sends a request to the Auth server (similar to {@link
	 * #getUser}) to verify the JWT.
	 *
	 * @param jwt An optional specific JWT you wish to verify, not the one you
	 *            can obtain from {@link #getSession}.
	 * @param options Various additional options that allow you to customize the
	 *                behavior of this method.
	 */
	getClaims(jwt?: string, options?: {
		/**
		 * @deprecated Please use options.jwks instead.
		 */
		keys?: JWK[];
		/** If set to `true` the `exp` claim will not be validated against the current time. */
		allowExpired?: boolean;
		/** If set, this JSON Web Key Set is going to have precedence over the cached value available on the server. */
		jwks?: {
			keys: JWK[];
		};
	}): Promise<{
		data: {
			claims: JwtPayload;
			header: JwtHeader;
			signature: Uint8Array;
		};
		error: null;
	} | {
		data: null;
		error: AuthError;
	} | {
		data: null;
		error: null;
	}>;
}
declare class WebAuthnError extends Error {
	code: WebAuthnErrorCode;
	protected __isWebAuthnError: boolean;
	constructor({ message, code, cause, name, }: {
		message: string;
		code: WebAuthnErrorCode;
		cause?: Error | unknown;
		name?: string;
	});
}
type WebAuthnErrorCode = "ERROR_CEREMONY_ABORTED" | "ERROR_INVALID_DOMAIN" | "ERROR_INVALID_RP_ID" | "ERROR_INVALID_USER_ID_LENGTH" | "ERROR_MALFORMED_PUBKEYCREDPARAMS" | "ERROR_AUTHENTICATOR_GENERAL_ERROR" | "ERROR_AUTHENTICATOR_MISSING_DISCOVERABLE_CREDENTIAL_SUPPORT" | "ERROR_AUTHENTICATOR_MISSING_USER_VERIFICATION_SUPPORT" | "ERROR_AUTHENTICATOR_PREVIOUSLY_REGISTERED" | "ERROR_AUTHENTICATOR_NO_SUPPORTED_PUBKEYCREDPARAMS_ALG" | "ERROR_AUTO_REGISTER_USER_VERIFICATION_FAILURE" | "ERROR_PASSTHROUGH_SEE_CAUSE_PROPERTY";
type ServerCredentialCreationOptions = PublicKeyCredentialCreationOptionsJSON$1;
type ServerCredentialRequestOptions = PublicKeyCredentialRequestOptionsJSON$1;
declare class WebAuthnApi {
	private client;
	enroll: typeof WebAuthnApi.prototype._enroll;
	challenge: typeof WebAuthnApi.prototype._challenge;
	verify: typeof WebAuthnApi.prototype._verify;
	authenticate: typeof WebAuthnApi.prototype._authenticate;
	register: typeof WebAuthnApi.prototype._register;
	constructor(client: GoTrueClient);
	/**
	 * Enroll a new WebAuthn factor.
	 * Creates an unverified WebAuthn factor that must be verified with a credential.
	 *
	 * @experimental This method is experimental and may change in future releases
	 * @param {Omit<MFAEnrollWebauthnParams, 'factorType'>} params - Enrollment parameters (friendlyName required)
	 * @returns {Promise<AuthMFAEnrollWebauthnResponse>} Enrolled factor details or error
	 * @see {@link https://w3c.github.io/webauthn/#sctn-registering-a-new-credential W3C WebAuthn Spec - Registering a New Credential}
	 */
	_enroll(params: Omit<MFAEnrollWebauthnParams, "factorType">): Promise<AuthMFAEnrollWebauthnResponse>;
	/**
	 * Challenge for WebAuthn credential creation or authentication.
	 * Combines server challenge with browser credential operations.
	 * Handles both registration (create) and authentication (request) flows.
	 *
	 * @experimental This method is experimental and may change in future releases
	 * @param {MFAChallengeWebauthnParams & { friendlyName?: string; signal?: AbortSignal }} params - Challenge parameters including factorId
	 * @param {Object} overrides - Allows you to override the parameters passed to navigator.credentials
	 * @param {PublicKeyCredentialCreationOptionsFuture} overrides.create - Override options for credential creation
	 * @param {PublicKeyCredentialRequestOptionsFuture} overrides.request - Override options for credential request
	 * @returns {Promise<RequestResult>} Challenge response with credential or error
	 * @see {@link https://w3c.github.io/webauthn/#sctn-credential-creation W3C WebAuthn Spec - Credential Creation}
	 * @see {@link https://w3c.github.io/webauthn/#sctn-verifying-assertion W3C WebAuthn Spec - Verifying Assertion}
	 */
	_challenge({ factorId, webauthn, friendlyName, signal, }: MFAChallengeWebauthnParams & {
		friendlyName?: string;
		signal?: AbortSignal;
	}, overrides?: {
		create?: Partial<PublicKeyCredentialCreationOptionsFuture>;
		request?: never;
	} | {
		create?: never;
		request?: Partial<PublicKeyCredentialRequestOptionsFuture>;
	}): Promise<RequestResult<{
		factorId: string;
		challengeId: string;
	} & {
		webauthn: StrictOmit<MFAVerifyWebauthnParamFields<"create" | "request">["webauthn"], "rpId" | "rpOrigins">;
	}, WebAuthnError | AuthError>>;
	/**
	 * Verify a WebAuthn credential with the server.
	 * Completes the WebAuthn ceremony by sending the credential to the server for verification.
	 *
	 * @experimental This method is experimental and may change in future releases
	 * @param {Object} params - Verification parameters
	 * @param {string} params.challengeId - ID of the challenge being verified
	 * @param {string} params.factorId - ID of the WebAuthn factor
	 * @param {MFAVerifyWebauthnParams<T>['webauthn']} params.webauthn - WebAuthn credential response
	 * @returns {Promise<AuthMFAVerifyResponse>} Verification result with session or error
	 * @see {@link https://w3c.github.io/webauthn/#sctn-verifying-assertion W3C WebAuthn Spec - Verifying an Authentication Assertion}
	 * */
	_verify<T extends "create" | "request">({ challengeId, factorId, webauthn, }: {
		challengeId: string;
		factorId: string;
		webauthn: MFAVerifyWebauthnParams<T>["webauthn"];
	}): Promise<AuthMFAVerifyResponse>;
	/**
	 * Complete WebAuthn authentication flow.
	 * Performs challenge and verification in a single operation for existing credentials.
	 *
	 * @experimental This method is experimental and may change in future releases
	 * @param {Object} params - Authentication parameters
	 * @param {string} params.factorId - ID of the WebAuthn factor to authenticate with
	 * @param {Object} params.webauthn - WebAuthn configuration
	 * @param {string} params.webauthn.rpId - Relying Party ID (defaults to current hostname)
	 * @param {string[]} params.webauthn.rpOrigins - Allowed origins (defaults to current origin)
	 * @param {AbortSignal} params.webauthn.signal - Optional abort signal
	 * @param {PublicKeyCredentialRequestOptionsFuture} overrides - Override options for navigator.credentials.get
	 * @returns {Promise<RequestResult<AuthMFAVerifyResponseData, WebAuthnError | AuthError>>} Authentication result
	 * @see {@link https://w3c.github.io/webauthn/#sctn-authentication W3C WebAuthn Spec - Authentication Ceremony}
	 * @see {@link https://developer.mozilla.org/en-US/docs/Web/API/PublicKeyCredentialRequestOptions MDN - PublicKeyCredentialRequestOptions}
	 */
	_authenticate({ factorId, webauthn: { rpId, rpOrigins, signal, }, }: {
		factorId: string;
		webauthn?: {
			rpId?: string;
			rpOrigins?: string[];
			signal?: AbortSignal;
		};
	}, overrides?: PublicKeyCredentialRequestOptionsFuture): Promise<RequestResult<AuthMFAVerifyResponseData, WebAuthnError | AuthError>>;
	/**
	 * Complete WebAuthn registration flow.
	 * Performs enrollment, challenge, and verification in a single operation for new credentials.
	 *
	 * @experimental This method is experimental and may change in future releases
	 * @param {Object} params - Registration parameters
	 * @param {string} params.friendlyName - User-friendly name for the credential
	 * @param {string} params.rpId - Relying Party ID (defaults to current hostname)
	 * @param {string[]} params.rpOrigins - Allowed origins (defaults to current origin)
	 * @param {AbortSignal} params.signal - Optional abort signal
	 * @param {PublicKeyCredentialCreationOptionsFuture} overrides - Override options for navigator.credentials.create
	 * @returns {Promise<RequestResult<AuthMFAVerifyResponseData, WebAuthnError | AuthError>>} Registration result
	 * @see {@link https://w3c.github.io/webauthn/#sctn-registering-a-new-credential W3C WebAuthn Spec - Registration Ceremony}
	 * @see {@link https://developer.mozilla.org/en-US/docs/Web/API/PublicKeyCredentialCreationOptions MDN - PublicKeyCredentialCreationOptions}
	 */
	_register({ friendlyName, webauthn: { rpId, rpOrigins, signal, }, }: {
		friendlyName: string;
		webauthn?: {
			rpId?: string;
			rpOrigins?: string[];
			signal?: AbortSignal;
		};
	}, overrides?: Partial<PublicKeyCredentialCreationOptionsFuture>): Promise<RequestResult<AuthMFAVerifyResponseData, WebAuthnError | AuthError>>;
}
/** One of the providers supported by GoTrue. */
export type Provider = "apple" | "azure" | "bitbucket" | "discord" | "facebook" | "figma" | "github" | "gitlab" | "google" | "kakao" | "keycloak" | "linkedin" | "linkedin_oidc" | "notion" | "slack" | "slack_oidc" | "spotify" | "twitch"
/** Uses OAuth 1.0a */
 | "twitter"
/** Uses OAuth 2.0 */
 | "x" | "workos" | "zoom" | "fly";
export type AuthChangeEventMFA = "MFA_CHALLENGE_VERIFIED";
export type AuthChangeEvent = "INITIAL_SESSION" | "PASSWORD_RECOVERY" | "SIGNED_IN" | "SIGNED_OUT" | "TOKEN_REFRESHED" | "USER_UPDATED" | AuthChangeEventMFA;
/**
 * Provide your own global lock implementation instead of the default
 * implementation. The function should acquire a lock for the duration of the
 * `fn` async function, such that no other client instances will be able to
 * hold it at the same time.
 *
 * @experimental
 *
 * @param name Name of the lock to be acquired.
 * @param acquireTimeout If negative, no timeout should occur. If positive it
 *                       should throw an Error with an `isAcquireTimeout`
 *                       property set to true if the operation fails to be
 *                       acquired after this much time (ms).
 * @param fn The operation to execute when the lock is acquired.
 */
export type LockFunc = <R>(name: string, acquireTimeout: number, fn: () => Promise<R>) => Promise<R>;
export type GoTrueClientOptions = {
	url?: string;
	headers?: {
		[key: string]: string;
	};
	storageKey?: string;
	/**
	 * Set to "true" if you want to automatically detect OAuth grants in the URL and sign in the user.
	 * Set to "false" to disable automatic detection.
	 * Set to a function to provide custom logic for determining if a URL contains a Velte auth callback.
	 * The function receives the current URL and parsed parameters, and should return true if the URL
	 * should be processed as a Velte auth callback, or false to ignore it.
	 *
	 * This is useful when your app uses other OAuth providers (e.g., Facebook Login) that also return
	 * access_token in the URL fragment, which would otherwise be incorrectly intercepted by Velte Auth.
	 *
	 * @example
	 * ```ts
	 * detectSessionInUrl: (url, params) => {
	 *   // Ignore Facebook OAuth redirects
	 *   if (url.pathname === '/facebook/redirect') return false
	 *   // Use default detection for other URLs
	 *   return Boolean(params.access_token || params.error_description)
	 * }
	 * ```
	 */
	detectSessionInUrl?: boolean | ((url: URL, params: {
		[parameter: string]: string;
	}) => boolean);
	autoRefreshToken?: boolean;
	persistSession?: boolean;
	storage?: SupportedStorage;
	/**
	 * Stores the user object in a separate storage location from the rest of the session data. When non-null, `storage` will only store a JSON object containing the access and refresh token and some adjacent metadata, while `userStorage` will only contain the user object under the key `storageKey + '-user'`.
	 *
	 * When this option is set and cookie storage is used, `getSession()` and other functions that load a session from the cookie store might not return back a user. It's very important to always use `getUser()` to fetch a user object in those scenarios.
	 *
	 * @experimental
	 */
	userStorage?: SupportedStorage;
	fetch?: Fetch$4;
	flowType?: AuthFlowType;
	debug?: boolean | ((message: string, ...args: any[]) => void);
	/**
	 * Provide your own locking mechanism based on the environment. By default no locking is done at this time.
	 *
	 * @experimental
	 */
	lock?: LockFunc;
	/**
	 * Set to "true" if there is a custom authorization header set globally.
	 * @experimental
	 */
	hasCustomAuthorizationHeader?: boolean;
	/**
	 * If there is an error with the query, throwOnError will reject the promise by
	 * throwing the error instead of returning it as part of a successful response.
	 */
	throwOnError?: boolean;
	/**
	 * The maximum time in milliseconds to wait for acquiring a cross-tab synchronization lock.
	 *
	 * When multiple browser tabs or windows use the auth client simultaneously, they coordinate
	 * via the Web Locks API to prevent race conditions during session refresh and other operations.
	 * This timeout controls how long to wait for the lock before failing.
	 *
	 * If the lock cannot be acquired within this time, a `LockAcquireTimeoutError` is thrown.
	 * You can catch this by checking `error.isAcquireTimeout === true`.
	 *
	 * - **Positive value**: Wait up to this many milliseconds before timing out
	 * - **Zero (0)**: Fail immediately if the lock is unavailable
	 * - **Negative value**: Wait indefinitely (not recommended - can cause deadlocks)
	 *
	 * @default 10000
	 *
	 * @example
	 * ```ts
	 * const client = createClient(url, key, {
	 *   auth: {
	 *     lockAcquireTimeout: 10000, // 10 seconds
	 *   },
	 * })
	 *
	 * try {
	 *   await client.auth.getSession()
	 * } catch (error) {
	 *   if (error.isAcquireTimeout) {
	 *     // Lock held by another tab/instance, or a previous operation is stuck.
	 *     // Consider: closing other tabs, increasing timeout, or restarting the browser.
	 *     console.error('Could not acquire lock within timeout period.')
	 *   }
	 * }
	 * ```
	 */
	lockAcquireTimeout?: number;
};
declare const WeakPasswordReasons: readonly [
	"length",
	"characters",
	"pwned"
];
type WeakPasswordReasons$1 = (typeof WeakPasswordReasons)[number];
export type WeakPassword = {
	reasons: WeakPasswordReasons$1[];
	message: string;
};
/**
 * Resolve mapped types and show the derived keys and their types when hovering in
 * VS Code, instead of just showing the names those mapped types are defined with.
 */
type Prettify$1<T> = T extends Function ? T : {
	[K in keyof T]: T[K];
};
/**
 * A stricter version of TypeScript's Omit that only allows omitting keys that actually exist.
 * This prevents typos and ensures type safety at compile time.
 * Unlike regular Omit, this will error if you try to omit a non-existent key.
 */
export type StrictOmit<T, K extends keyof T> = Omit<T, K>;
/**
 * a shared result type that encapsulates errors instead of throwing them, allows you to optionally specify the ErrorType
 */
export type RequestResult<T, ErrorType extends Error = AuthError> = {
	data: T;
	error: null;
} | {
	data: null;
	error: Error extends AuthError ? AuthError : ErrorType;
};
/**
 * similar to RequestResult except it allows you to destructure the possible shape of the success response
 *  {@see RequestResult}
 */
export type RequestResultSafeDestructure<T> = {
	data: T;
	error: null;
} | {
	data: T extends object ? {
		[K in keyof T]: null;
	} : null;
	error: AuthError;
};
export type AuthResponse = RequestResultSafeDestructure<{
	user: User | null;
	session: Session | null;
}>;
export type AuthResponsePassword = RequestResultSafeDestructure<{
	user: User | null;
	session: Session | null;
	weak_password?: WeakPassword | null;
}>;
/**
 * AuthOtpResponse is returned when OTP is used.
 *
 * {@see AuthResponse}
 */
export type AuthOtpResponse = RequestResultSafeDestructure<{
	user: null;
	session: null;
	messageId?: string | null;
}>;
export type AuthTokenResponse = RequestResultSafeDestructure<{
	user: User;
	session: Session;
}>;
export type AuthTokenResponsePassword = RequestResultSafeDestructure<{
	user: User;
	session: Session;
	weakPassword?: WeakPassword;
}>;
export type OAuthResponse = {
	data: {
		provider: Provider;
		url: string;
	};
	error: null;
} | {
	data: {
		provider: Provider;
		url: null;
	};
	error: AuthError;
};
export type SSOResponse = RequestResult<{
	/**
	 * URL to open in a browser which will complete the sign-in flow by
	 * taking the user to the identity provider's authentication flow.
	 *
	 * On browsers you can set the URL to `window.location.href` to take
	 * the user to the authentication flow.
	 */
	url: string;
}>;
export type UserResponse = RequestResultSafeDestructure<{
	user: User;
}>;
export interface Session {
	/**
	 * The oauth provider token. If present, this can be used to make external API requests to the oauth provider used.
	 */
	provider_token?: string | null;
	/**
	 * The oauth provider refresh token. If present, this can be used to refresh the provider_token via the oauth provider's API.
	 * Not all oauth providers return a provider refresh token. If the provider_refresh_token is missing, please refer to the oauth provider's documentation for information on how to obtain the provider refresh token.
	 */
	provider_refresh_token?: string | null;
	/**
	 * The access token jwt. It is recommended to set the JWT_EXPIRY to a shorter expiry value.
	 */
	access_token: string;
	/**
	 * A one-time used refresh token that never expires.
	 */
	refresh_token: string;
	/**
	 * The number of seconds until the token expires (since it was issued). Returned when a login is confirmed.
	 */
	expires_in: number;
	/**
	 * A timestamp of when the token will expire. Returned when a login is confirmed.
	 */
	expires_at?: number;
	token_type: "bearer";
	/**
	 * When using a separate user storage, accessing properties of this object will throw an error.
	 */
	user: User;
}
declare const AMRMethods: readonly [
	"password",
	"otp",
	"oauth",
	"totp",
	"mfa/totp",
	"mfa/phone",
	"mfa/webauthn",
	"anonymous",
	"sso/saml",
	"magiclink",
	"web3",
	"oauth_provider/authorization_code"
];
export type AMRMethod = (typeof AMRMethods)[number] | (string & {});
/**
 * An authentication method reference (AMR) entry.
 *
 * An entry designates what method was used by the user to verify their
 * identity and at what time.
 *
 * Note: Custom access token hooks can return AMR claims as either:
 * - An array of AMREntry objects (detailed format with timestamps)
 * - An array of strings (RFC-8176 compliant format)
 *
 * @see {@link GoTrueMFAApi#getAuthenticatorAssuranceLevel}.
 */
export interface AMREntry {
	/** Authentication method name. */
	method: AMRMethod;
	/**
	 * Timestamp when the method was successfully used. Represents number of
	 * seconds since 1st January 1970 (UNIX epoch) in UTC.
	 */
	timestamp: number;
}
export interface UserIdentity {
	id: string;
	user_id: string;
	identity_data?: {
		[key: string]: any;
	};
	identity_id: string;
	provider: string;
	created_at?: string;
	last_sign_in_at?: string;
	updated_at?: string;
}
declare const FactorTypes: readonly [
	"totp",
	"phone",
	"webauthn"
];
/**
 * Type of factor. `totp` and `phone` supported with this version
 */
export type FactorType = (typeof FactorTypes)[number];
declare const FactorVerificationStatuses: readonly [
	"verified",
	"unverified"
];
type FactorVerificationStatus = (typeof FactorVerificationStatuses)[number];
/**
 * A MFA factor.
 *
 * @see {@link GoTrueMFAApi#enroll}
 * @see {@link GoTrueMFAApi#listFactors}
 * @see {@link GoTrueMFAAdminApi#listFactors}
 */
export type Factor<Type extends FactorType = FactorType, Status extends FactorVerificationStatus = (typeof FactorVerificationStatuses)[number]> = {
	/** ID of the factor. */
	id: string;
	/** Friendly name of the factor, useful to disambiguate between multiple factors. */
	friendly_name?: string;
	/**
	 * Type of factor. `totp` and `phone` supported with this version
	 */
	factor_type: Type;
	/**
	 * The verification status of the factor, default is `unverified` after `.enroll()`, then `verified` after the user verifies it with `.verify()`
	 */
	status: Status;
	created_at: string;
	updated_at: string;
	last_challenged_at?: string;
};
export interface UserAppMetadata {
	/**
	 * The first provider that the user used to sign up with.
	 */
	provider?: string;
	/**
	 * A list of all providers that the user has linked to their account.
	 */
	providers?: string[];
	[key: string]: any;
}
export interface UserMetadata {
	[key: string]: any;
}
export interface User {
	id: string;
	app_metadata: UserAppMetadata;
	user_metadata: UserMetadata;
	aud: string;
	confirmation_sent_at?: string;
	recovery_sent_at?: string;
	email_change_sent_at?: string;
	new_email?: string;
	new_phone?: string;
	invited_at?: string;
	action_link?: string;
	email?: string;
	phone?: string;
	created_at: string;
	confirmed_at?: string;
	email_confirmed_at?: string;
	phone_confirmed_at?: string;
	last_sign_in_at?: string;
	role?: string;
	updated_at?: string;
	identities?: UserIdentity[];
	is_anonymous?: boolean;
	is_sso_user?: boolean;
	factors?: (Factor<FactorType, "verified"> | Factor<FactorType, "unverified">)[];
	deleted_at?: string;
	banned_until?: string;
}
export interface UserAttributes {
	/**
	 * The user's email.
	 */
	email?: string;
	/**
	 * The user's phone.
	 */
	phone?: string;
	/**
	 * The user's password.
	 */
	password?: string;
	/**
	 * The nonce sent for reauthentication if the user's password is to be updated.
	 *
	 * Call reauthenticate() to obtain the nonce first.
	 */
	nonce?: string;
	/**
	 * A custom data object to store the user's metadata. This maps to the `auth.users.raw_user_meta_data` column.
	 *
	 * The `data` should be a JSON object that includes user-specific info, such as their first and last name.
	 *
	 */
	data?: object;
}
export interface AdminUserAttributes extends Omit<UserAttributes, "data"> {
	/**
	 * A custom data object to store the user's metadata. This maps to the `auth.users.raw_user_meta_data` column.
	 *
	 *
	 * The `user_metadata` should be a JSON object that includes user-specific info, such as their first and last name.
	 *
	 * Note: When using the GoTrueAdminApi and wanting to modify a user's metadata,
	 * this attribute is used instead of UserAttributes data.
	 *
	 */
	user_metadata?: object;
	/**
	 * A custom data object to store the user's application specific metadata. This maps to the `auth.users.app_metadata` column.
	 *
	 * Only a service role can modify.
	 *
	 * The `app_metadata` should be a JSON object that includes app-specific info, such as identity providers, roles, and other
	 * access control information.
	 */
	app_metadata?: object;
	/**
	 * Sets the user's email as confirmed when true, or unconfirmed when false.
	 *
	 * Only a service role can modify.
	 */
	email_confirm?: boolean;
	/**
	 * Sets the user's phone as confirmed when true, or unconfirmed when false.
	 *
	 * Only a service role can modify.
	 */
	phone_confirm?: boolean;
	/**
	 * Determines how long a user is banned for.
	 *
	 * The format for the ban duration follows a strict sequence of decimal numbers with a unit suffix.
	 * Valid time units are "ns", "us" (or "µs"), "ms", "s", "m", "h".
	 *
	 * For example, some possible durations include: '300ms', '2h45m'.
	 *
	 * Setting the ban duration to 'none' lifts the ban on the user.
	 */
	ban_duration?: string | "none";
	/**
	 * The `role` claim set in the user's access token JWT.
	 *
	 * When a user signs up, this role is set to `authenticated` by default. You should only modify the `role` if you need to provision several levels of admin access that have different permissions on individual columns in your database.
	 *
	 * Setting this role to `service_role` is not recommended as it grants the user admin privileges.
	 */
	role?: string;
	/**
	 * The `password_hash` for the user's password.
	 *
	 * Allows you to specify a password hash for the user. This is useful for migrating a user's password hash from another service.
	 *
	 * Supports bcrypt, scrypt (firebase), and argon2 password hashes.
	 */
	password_hash?: string;
	/**
	 * The `id` for the user.
	 *
	 * Allows you to overwrite the default `id` set for the user.
	 */
	id?: string;
}
export interface Subscription {
	/**
	 * A unique identifier for this subscription, set by the client.
	 * This is an internal identifier used for managing callbacks and should not be
	 * relied upon by application code. Use the unsubscribe() method to remove listeners.
	 */
	id: string | symbol;
	/**
	 * The function to call every time there is an event. eg: (eventName) => {}
	 */
	callback: (event: AuthChangeEvent, session: Session | null) => void;
	/**
	 * Call this to remove the listener.
	 */
	unsubscribe: () => void;
}
export type SignInAnonymouslyCredentials = {
	options?: {
		/**
		 * A custom data object to store the user's metadata. This maps to the `auth.users.raw_user_meta_data` column.
		 *
		 * The `data` should be a JSON object that includes user-specific info, such as their first and last name.
		 */
		data?: object;
		/** Verification token received when the user completes the captcha on the site. */
		captchaToken?: string;
	};
};
export type SignUpWithPasswordCredentials = Prettify$1<PasswordCredentialsBase & {
	options?: {
		emailRedirectTo?: string;
		data?: object;
		captchaToken?: string;
		channel?: "sms" | "whatsapp";
	};
}>;
type PasswordCredentialsBase = {
	email: string;
	password: string;
} | {
	phone: string;
	password: string;
};
export type SignInWithPasswordCredentials = PasswordCredentialsBase & {
	options?: {
		captchaToken?: string;
	};
};
export type SignInWithPasswordlessCredentials = {
	/** The user's email address. */
	email: string;
	options?: {
		/** The redirect url embedded in the email link */
		emailRedirectTo?: string;
		/** If set to false, this method will not create a new user. Defaults to true. */
		shouldCreateUser?: boolean;
		/**
		 * A custom data object to store the user's metadata. This maps to the `auth.users.raw_user_meta_data` column.
		 *
		 * The `data` should be a JSON object that includes user-specific info, such as their first and last name.
		 */
		data?: object;
		/** Verification token received when the user completes the captcha on the site. */
		captchaToken?: string;
	};
} | {
	/** The user's phone number. */
	phone: string;
	options?: {
		/** If set to false, this method will not create a new user. Defaults to true. */
		shouldCreateUser?: boolean;
		/**
		 * A custom data object to store the user's metadata. This maps to the `auth.users.raw_user_meta_data` column.
		 *
		 * The `data` should be a JSON object that includes user-specific info, such as their first and last name.
		 */
		data?: object;
		/** Verification token received when the user completes the captcha on the site. */
		captchaToken?: string;
		/** Messaging channel to use (e.g. whatsapp or sms) */
		channel?: "sms" | "whatsapp";
	};
};
export type AuthFlowType = "implicit" | "pkce";
export type SignInWithOAuthCredentials = {
	/** One of the providers supported by GoTrue. */
	provider: Provider;
	options?: {
		/** A URL to send the user to after they are confirmed. */
		redirectTo?: string;
		/** A space-separated list of scopes granted to the OAuth application. */
		scopes?: string;
		/** An object of query params */
		queryParams?: {
			[key: string]: string;
		};
		/** If set to true does not immediately redirect the current browser context to visit the OAuth authorization page for the provider. */
		skipBrowserRedirect?: boolean;
	};
};
export type SignInWithIdTokenCredentials = {
	/** Provider name or OIDC `iss` value identifying which provider should be used to verify the provided token. Supported names: `google`, `apple`, `azure`, `facebook`, `kakao`, `keycloak` (deprecated). */
	provider: "google" | "apple" | "azure" | "facebook" | "kakao" | (string & {});
	/** OIDC ID token issued by the specified provider. The `iss` claim in the ID token must match the supplied provider. Some ID tokens contain an `at_hash` which require that you provide an `access_token` value to be accepted properly. If the token contains a `nonce` claim you must supply the nonce used to obtain the ID token. */
	token: string;
	/** If the ID token contains an `at_hash` claim, then the hash of this value is compared to the value in the ID token. */
	access_token?: string;
	/** If the ID token contains a `nonce` claim, then the hash of this value is compared to the value in the ID token. */
	nonce?: string;
	options?: {
		/** Verification token received when the user completes the captcha on the site. */
		captchaToken?: string;
	};
};
export type SolanaWallet = {
	signIn?: (...inputs: SolanaSignInInput[]) => Promise<SolanaSignInOutput | SolanaSignInOutput[]>;
	publicKey?: {
		toBase58: () => string;
	} | null;
	signMessage?: (message: Uint8Array, encoding?: "utf8" | string) => Promise<Uint8Array> | undefined;
};
export type SolanaWeb3Credentials = {
	chain: "solana";
	/** Wallet interface to use. If not specified will default to `window.solana`. */
	wallet?: SolanaWallet;
	/** Optional statement to include in the Sign in with Solana message. Must not include new line characters. Most wallets like Phantom **require specifying a statement!** */
	statement?: string;
	options?: {
		/** URL to use with the wallet interface. Some wallets do not allow signing a message for URLs different from the current page. */
		url?: string;
		/** Verification token received when the user completes the captcha on the site. */
		captchaToken?: string;
		signInWithSolana?: Partial<Omit<SolanaSignInInput, "version" | "chain" | "domain" | "uri" | "statement">>;
	};
} | {
	chain: "solana";
	/** Sign in with Solana compatible message. Must include `Issued At`, `URI` and `Version`. */
	message: string;
	/** Ed25519 signature of the message. */
	signature: Uint8Array;
	options?: {
		/** Verification token received when the user completes the captcha on the site. */
		captchaToken?: string;
	};
};
export type EthereumWallet = EIP1193Provider;
export type EthereumWeb3Credentials = {
	chain: "ethereum";
	/** Wallet interface to use. If not specified will default to `window.ethereum`. */
	wallet?: EthereumWallet;
	/** Optional statement to include in the Sign in with Ethereum message. Must not include new line characters. Most wallets like Phantom **require specifying a statement!** */
	statement?: string;
	options?: {
		/** URL to use with the wallet interface. Some wallets do not allow signing a message for URLs different from the current page. */
		url?: string;
		/** Verification token received when the user completes the captcha on the site. */
		captchaToken?: string;
		signInWithEthereum?: Partial<Omit<EthereumSignInInput, "version" | "domain" | "uri" | "statement">>;
	};
} | {
	chain: "ethereum";
	/** Sign in with Ethereum compatible message. Must include `Issued At`, `URI` and `Version`. */
	message: string;
	/** Ethereum curve (secp256k1) signature of the message. */
	signature: Hex;
	options?: {
		/** Verification token received when the user completes the captcha on the site. */
		captchaToken?: string;
	};
};
export type Web3Credentials = SolanaWeb3Credentials | EthereumWeb3Credentials;
export type VerifyOtpParams = VerifyMobileOtpParams | VerifyEmailOtpParams | VerifyTokenHashParams;
export interface VerifyMobileOtpParams {
	/** The user's phone number. */
	phone: string;
	/** The otp sent to the user's phone number. */
	token: string;
	/** The user's verification type. */
	type: MobileOtpType;
	options?: {
		/** A URL to send the user to after they are confirmed. */
		redirectTo?: string;
		/**
		 * Verification token received when the user completes the captcha on the site.
		 *
		 * @deprecated
		 */
		captchaToken?: string;
	};
}
export interface VerifyEmailOtpParams {
	/** The user's email address. */
	email: string;
	/** The otp sent to the user's email address. */
	token: string;
	/** The user's verification type. */
	type: EmailOtpType;
	options?: {
		/** A URL to send the user to after they are confirmed. */
		redirectTo?: string;
		/** Verification token received when the user completes the captcha on the site.
		 *
		 * @deprecated
		 */
		captchaToken?: string;
	};
}
export interface VerifyTokenHashParams {
	/** The token hash used in an email link */
	token_hash: string;
	/** The user's verification type. */
	type: EmailOtpType;
}
export type MobileOtpType = "sms" | "phone_change";
export type EmailOtpType = "signup" | "invite" | "magiclink" | "recovery" | "email_change" | "email";
export type ResendParams = {
	type: Extract<EmailOtpType, "signup" | "email_change">;
	email: string;
	options?: {
		/** A URL to send the user to after they have signed-in. */
		emailRedirectTo?: string;
		/** Verification token received when the user completes the captcha on the site. */
		captchaToken?: string;
	};
} | {
	type: Extract<MobileOtpType, "sms" | "phone_change">;
	phone: string;
	options?: {
		/** Verification token received when the user completes the captcha on the site. */
		captchaToken?: string;
	};
};
export type SignInWithSSO = {
	/** UUID of the SSO provider to invoke single-sign on to. */
	providerId: string;
	options?: {
		/** A URL to send the user to after they have signed-in. */
		redirectTo?: string;
		/** Verification token received when the user completes the captcha on the site. */
		captchaToken?: string;
		/**
		 * If set to true, the redirect will not happen on the client side.
		 * This parameter is used when you wish to handle the redirect yourself.
		 * Defaults to false.
		 */
		skipBrowserRedirect?: boolean;
	};
} | {
	/** Domain name of the organization for which to invoke single-sign on. */
	domain: string;
	options?: {
		/** A URL to send the user to after they have signed-in. */
		redirectTo?: string;
		/** Verification token received when the user completes the captcha on the site. */
		captchaToken?: string;
		/**
		 * If set to true, the redirect will not happen on the client side.
		 * This parameter is used when you wish to handle the redirect yourself.
		 * Defaults to false.
		 */
		skipBrowserRedirect?: boolean;
	};
};
export type GenerateSignupLinkParams = {
	type: "signup";
	email: string;
	password: string;
	options?: Pick<GenerateLinkOptions, "data" | "redirectTo">;
};
export type GenerateInviteOrMagiclinkParams = {
	type: "invite" | "magiclink";
	/** The user's email */
	email: string;
	options?: Pick<GenerateLinkOptions, "data" | "redirectTo">;
};
export type GenerateRecoveryLinkParams = {
	type: "recovery";
	/** The user's email */
	email: string;
	options?: Pick<GenerateLinkOptions, "redirectTo">;
};
export type GenerateEmailChangeLinkParams = {
	type: "email_change_current" | "email_change_new";
	/** The user's email */
	email: string;
	/**
	 * The user's new email. Only required if type is 'email_change_current' or 'email_change_new'.
	 */
	newEmail: string;
	options?: Pick<GenerateLinkOptions, "redirectTo">;
};
export interface GenerateLinkOptions {
	/**
	 * A custom data object to store the user's metadata. This maps to the `auth.users.raw_user_meta_data` column.
	 *
	 * The `data` should be a JSON object that includes user-specific info, such as their first and last name.
	 */
	data?: object;
	/** The URL which will be appended to the email link generated. */
	redirectTo?: string;
}
export type GenerateLinkParams = GenerateSignupLinkParams | GenerateInviteOrMagiclinkParams | GenerateRecoveryLinkParams | GenerateEmailChangeLinkParams;
export type GenerateLinkResponse = RequestResultSafeDestructure<{
	properties: GenerateLinkProperties;
	user: User;
}>;
/** The properties related to the email link generated  */
export type GenerateLinkProperties = {
	/**
	 * The email link to send to the user.
	 * The action_link follows the following format: auth/v1/verify?type={verification_type}&token={hashed_token}&redirect_to={redirect_to}
	 * */
	action_link: string;
	/**
	 * The raw email OTP.
	 * You should send this in the email if you want your users to verify using an OTP instead of the action link.
	 * */
	email_otp: string;
	/**
	 * The hashed token appended to the action link.
	 * */
	hashed_token: string;
	/** The URL appended to the action link. */
	redirect_to: string;
	/** The verification type that the email link is associated to. */
	verification_type: GenerateLinkType;
};
export type GenerateLinkType = "signup" | "invite" | "magiclink" | "recovery" | "email_change_current" | "email_change_new";
export type MFAEnrollParams = MFAEnrollTOTPParams | MFAEnrollPhoneParams | MFAEnrollWebauthnParams;
export type MFAUnenrollParams = {
	/** ID of the factor being unenrolled. */
	factorId: string;
};
type MFAVerifyParamsBase = {
	/** ID of the factor being verified. Returned in enroll(). */
	factorId: string;
	/** ID of the challenge being verified. Returned in challenge(). */
	challengeId: string;
};
type MFAVerifyTOTPParamFields = {
	/** Verification code provided by the user. */
	code: string;
};
export type MFAVerifyTOTPParams = Prettify$1<MFAVerifyParamsBase & MFAVerifyTOTPParamFields>;
type MFAVerifyPhoneParamFields = MFAVerifyTOTPParamFields;
export type MFAVerifyPhoneParams = Prettify$1<MFAVerifyParamsBase & MFAVerifyPhoneParamFields>;
type MFAVerifyWebauthnParamFieldsBase = {
	/** Relying party ID */
	rpId: string;
	/** Relying party origins */
	rpOrigins?: string[];
};
type MFAVerifyWebauthnCredentialParamFields<T extends "create" | "request" = "create" | "request"> = {
	/** Operation type */
	type: T;
	/** Creation response from the authenticator (for enrollment/unverified factors) */
	credential_response: T extends "create" ? RegistrationCredential : AuthenticationCredential;
};
/**
 * WebAuthn-specific fields for MFA verification.
 * Supports both credential creation (registration) and request (authentication) flows.
 * @template T - Type of WebAuthn operation: 'create' for registration, 'request' for authentication
 */
export type MFAVerifyWebauthnParamFields<T extends "create" | "request" = "create" | "request"> = {
	webauthn: MFAVerifyWebauthnParamFieldsBase & MFAVerifyWebauthnCredentialParamFields<T>;
};
/**
 * Parameters for WebAuthn MFA verification.
 * Used to verify WebAuthn credentials after challenge.
 * @template T - Type of WebAuthn operation: 'create' for registration, 'request' for authentication
 * @see {@link https://w3c.github.io/webauthn/#sctn-verifying-assertion W3C WebAuthn Spec - Verifying an Authentication Assertion}
 */
export type MFAVerifyWebauthnParams<T extends "create" | "request" = "create" | "request"> = Prettify$1<MFAVerifyParamsBase & MFAVerifyWebauthnParamFields<T>>;
export type MFAVerifyParams = MFAVerifyTOTPParams | MFAVerifyPhoneParams | MFAVerifyWebauthnParams;
type MFAChallengeParamsBase = {
	/** ID of the factor to be challenged. Returned in enroll(). */
	factorId: string;
};
declare const MFATOTPChannels: readonly [
	"sms",
	"whatsapp"
];
export type MFATOTPChannel = (typeof MFATOTPChannels)[number];
export type MFAChallengeTOTPParams = Prettify$1<MFAChallengeParamsBase>;
type MFAChallengePhoneParamFields<Channel extends MFATOTPChannel = MFATOTPChannel> = {
	/** Messaging channel to use (e.g. whatsapp or sms). Only relevant for phone factors */
	channel: Channel;
};
export type MFAChallengePhoneParams = Prettify$1<MFAChallengeParamsBase & MFAChallengePhoneParamFields>;
type MFAChallengeWebauthnParamFields = {
	webauthn: {
		/** Relying party ID */
		rpId: string;
		/** Relying party origins*/
		rpOrigins?: string[];
	};
};
/**
 * Parameters for initiating a WebAuthn MFA challenge.
 * Includes Relying Party information needed for WebAuthn ceremonies.
 * @see {@link https://w3c.github.io/webauthn/#sctn-rp-operations W3C WebAuthn Spec - Relying Party Operations}
 */
export type MFAChallengeWebauthnParams = Prettify$1<MFAChallengeParamsBase & MFAChallengeWebauthnParamFields>;
export type MFAChallengeParams = MFAChallengeTOTPParams | MFAChallengePhoneParams | MFAChallengeWebauthnParams;
type MFAChallengeAndVerifyParamsBase = Omit<MFAVerifyParamsBase, "challengeId">;
type MFAChallengeAndVerifyTOTPParamFields = MFAVerifyTOTPParamFields;
type MFAChallengeAndVerifyTOTPParams = Prettify$1<MFAChallengeAndVerifyParamsBase & MFAChallengeAndVerifyTOTPParamFields>;
export type MFAChallengeAndVerifyParams = MFAChallengeAndVerifyTOTPParams;
/**
 * Data returned after successful MFA verification.
 * Contains new session tokens and updated user information.
 */
export type AuthMFAVerifyResponseData = {
	/** New access token (JWT) after successful verification. */
	access_token: string;
	/** Type of token, always `bearer`. */
	token_type: "bearer";
	/** Number of seconds in which the access token will expire. */
	expires_in: number;
	/** Refresh token you can use to obtain new access tokens when expired. */
	refresh_token: string;
	/** Updated user profile. */
	user: User;
};
/**
 * Response type for MFA verification operations.
 * Returns session tokens on successful verification.
 */
export type AuthMFAVerifyResponse = RequestResult<AuthMFAVerifyResponseData>;
export type AuthMFAEnrollResponse = AuthMFAEnrollTOTPResponse | AuthMFAEnrollPhoneResponse | AuthMFAEnrollWebauthnResponse;
export type AuthMFAUnenrollResponse = RequestResult<{
	/** ID of the factor that was successfully unenrolled. */
	id: string;
}>;
type AuthMFAChallengeResponseBase<T extends FactorType> = {
	/** ID of the newly created challenge. */
	id: string;
	/** Factor Type which generated the challenge */
	type: T;
	/** Timestamp in UNIX seconds when this challenge will no longer be usable. */
	expires_at: number;
};
type AuthMFAChallengeTOTPResponseFields = {};
export type AuthMFAChallengeTOTPResponse = RequestResult<Prettify$1<AuthMFAChallengeResponseBase<"totp"> & AuthMFAChallengeTOTPResponseFields>>;
type AuthMFAChallengePhoneResponseFields = {};
export type AuthMFAChallengePhoneResponse = RequestResult<Prettify$1<AuthMFAChallengeResponseBase<"phone"> & AuthMFAChallengePhoneResponseFields>>;
type AuthMFAChallengeWebauthnResponseFields = {
	webauthn: {
		type: "create";
		credential_options: {
			publicKey: PublicKeyCredentialCreationOptionsFuture;
		};
	} | {
		type: "request";
		credential_options: {
			publicKey: PublicKeyCredentialRequestOptionsFuture;
		};
	};
};
/**
 * Response type for WebAuthn MFA challenge.
 * Contains credential creation or request options from the server.
 * @see {@link https://w3c.github.io/webauthn/#sctn-credential-creation W3C WebAuthn Spec - Credential Creation}
 */
export type AuthMFAChallengeWebauthnResponse = RequestResult<Prettify$1<AuthMFAChallengeResponseBase<"webauthn"> & AuthMFAChallengeWebauthnResponseFields>>;
type AuthMFAChallengeWebauthnResponseFieldsJSON = {
	webauthn: {
		type: "create";
		credential_options: {
			publicKey: ServerCredentialCreationOptions;
		};
	} | {
		type: "request";
		credential_options: {
			publicKey: ServerCredentialRequestOptions;
		};
	};
};
/**
 * JSON-serializable version of WebAuthn challenge response.
 * Used for server communication with base64url-encoded binary fields.
 */
export type AuthMFAChallengeWebauthnResponseDataJSON = Prettify$1<AuthMFAChallengeResponseBase<"webauthn"> & AuthMFAChallengeWebauthnResponseFieldsJSON>;
/**
 * Server response type for WebAuthn MFA challenge.
 * Contains JSON-formatted WebAuthn options ready for browser API.
 */
export type AuthMFAChallengeWebauthnServerResponse = RequestResult<AuthMFAChallengeWebauthnResponseDataJSON>;
export type AuthMFAChallengeResponse = AuthMFAChallengeTOTPResponse | AuthMFAChallengePhoneResponse | AuthMFAChallengeWebauthnResponse;
/** response of ListFactors, which should contain all the types of factors that are available, this ensures we always include all */
export type AuthMFAListFactorsResponse<T extends typeof FactorTypes = typeof FactorTypes> = RequestResult<{
	/** All available factors (verified and unverified). */
	all: Prettify$1<Factor>[];
} & {
	[K in T[number]]: Prettify$1<Factor<K, "verified">>[];
}>;
export type AuthenticatorAssuranceLevels = "aal1" | "aal2";
export type AuthMFAGetAuthenticatorAssuranceLevelResponse = RequestResult<{
	/** Current AAL level of the session. */
	currentLevel: AuthenticatorAssuranceLevels | null;
	/**
	 * Next possible AAL level for the session. If the next level is higher
	 * than the current one, the user should go through MFA.
	 *
	 * @see {@link GoTrueMFAApi#challenge}
	 */
	nextLevel: AuthenticatorAssuranceLevels | null;
	/**
	 * A list of all authentication methods attached to this session. Use
	 * the information here to detect the last time a user verified a
	 * factor, for example if implementing a step-up scenario.
	 *
	 * Supports both RFC-8176 compliant format (string[]) and detailed format (AMREntry[]).
	 * - String format: ['password', 'otp'] - RFC-8176 compliant
	 * - Object format: [{ method: 'password', timestamp: 1234567890 }] - includes timestamps
	 */
	currentAuthenticationMethods: AMREntry[] | string[];
}>;
/**
 * Contains the full multi-factor authentication API.
 *
 */
export interface GoTrueMFAApi {
	/**
	 * Starts the enrollment process for a new Multi-Factor Authentication (MFA)
	 * factor. This method creates a new `unverified` factor.
	 * To verify a factor, present the QR code or secret to the user and ask them to add it to their
	 * authenticator app.
	 * The user has to enter the code from their authenticator app to verify it.
	 *
	 * Upon verifying a factor, all other sessions are logged out and the current session's authenticator level is promoted to `aal2`.
	 */
	enroll(params: MFAEnrollTOTPParams): Promise<AuthMFAEnrollTOTPResponse>;
	enroll(params: MFAEnrollPhoneParams): Promise<AuthMFAEnrollPhoneResponse>;
	enroll(params: MFAEnrollWebauthnParams): Promise<AuthMFAEnrollWebauthnResponse>;
	enroll(params: MFAEnrollParams): Promise<AuthMFAEnrollResponse>;
	/**
	 * Prepares a challenge used to verify that a user has access to a MFA
	 * factor.
	 */
	challenge(params: MFAChallengeTOTPParams): Promise<Prettify$1<AuthMFAChallengeTOTPResponse>>;
	challenge(params: MFAChallengePhoneParams): Promise<Prettify$1<AuthMFAChallengePhoneResponse>>;
	challenge(params: MFAChallengeWebauthnParams): Promise<Prettify$1<AuthMFAChallengeWebauthnResponse>>;
	challenge(params: MFAChallengeParams): Promise<AuthMFAChallengeResponse>;
	/**
	 * Verifies a code against a challenge. The verification code is
	 * provided by the user by entering a code seen in their authenticator app.
	 */
	verify(params: MFAVerifyTOTPParams): Promise<AuthMFAVerifyResponse>;
	verify(params: MFAVerifyPhoneParams): Promise<AuthMFAVerifyResponse>;
	verify(params: MFAVerifyWebauthnParams): Promise<AuthMFAVerifyResponse>;
	verify(params: MFAVerifyParams): Promise<AuthMFAVerifyResponse>;
	/**
	 * Unenroll removes a MFA factor.
	 * A user has to have an `aal2` authenticator level in order to unenroll a `verified` factor.
	 */
	unenroll(params: MFAUnenrollParams): Promise<AuthMFAUnenrollResponse>;
	/**
	 * Helper method which creates a challenge and immediately uses the given code to verify against it thereafter. The verification code is
	 * provided by the user by entering a code seen in their authenticator app.
	 */
	challengeAndVerify(params: MFAChallengeAndVerifyParams): Promise<AuthMFAVerifyResponse>;
	/**
	 * Returns the list of MFA factors enabled for this user.
	 *
	 * @see {@link GoTrueMFAApi#enroll}
	 * @see {@link GoTrueMFAApi#getAuthenticatorAssuranceLevel}
	 * @see {@link GoTrueClient#getUser}
	 *
	 */
	listFactors(): Promise<AuthMFAListFactorsResponse>;
	/**
	 * Returns the Authenticator Assurance Level (AAL) for the active session.
	 *
	 * - `aal1` (or `null`) means that the user's identity has been verified only
	 * with a conventional login (email+password, OTP, magic link, social login,
	 * etc.).
	 * - `aal2` means that the user's identity has been verified both with a conventional login and at least one MFA factor.
	 *
	 * Although this method returns a promise, it's fairly quick (microseconds)
	 * and rarely uses the network. You can use this to check whether the current
	 * user needs to be shown a screen to verify their MFA factors.
	 *
	 */
	getAuthenticatorAssuranceLevel(): Promise<AuthMFAGetAuthenticatorAssuranceLevelResponse>;
	webauthn: WebAuthnApi;
}
/**
 * @expermental
 */
export type AuthMFAAdminDeleteFactorResponse = RequestResult<{
	/** ID of the factor that was successfully deleted. */
	id: string;
}>;
/**
 * @expermental
 */
export type AuthMFAAdminDeleteFactorParams = {
	/** ID of the MFA factor to delete. */
	id: string;
	/** ID of the user whose factor is being deleted. */
	userId: string;
};
/**
 * @expermental
 */
export type AuthMFAAdminListFactorsResponse = RequestResult<{
	/** All factors attached to the user. */
	factors: Factor[];
}>;
/**
 * @expermental
 */
export type AuthMFAAdminListFactorsParams = {
	/** ID of the user. */
	userId: string;
};
/**
 * Contains the full multi-factor authentication administration API.
 *
 * @expermental
 */
export interface GoTrueAdminMFAApi {
	/**
	 * Lists all factors associated to a user.
	 *
	 */
	listFactors(params: AuthMFAAdminListFactorsParams): Promise<AuthMFAAdminListFactorsResponse>;
	/**
	 * Deletes a factor on a user. This will log the user out of all active
	 * sessions if the deleted factor was verified.
	 *
	 * @see {@link GoTrueMFAApi#unenroll}
	 *
	 * @expermental
	 */
	deleteFactor(params: AuthMFAAdminDeleteFactorParams): Promise<AuthMFAAdminDeleteFactorResponse>;
}
type AnyFunction = (...args: any[]) => any;
type MaybePromisify<T> = T | Promise<T>;
type PromisifyMethods<T> = {
	[K in keyof T]: T[K] extends AnyFunction ? (...args: Parameters<T[K]>) => MaybePromisify<ReturnType<T[K]>> : T[K];
};
export type SupportedStorage = PromisifyMethods<Pick<Storage, "getItem" | "setItem" | "removeItem">> & {
	/**
	 * If set to `true` signals to the library that the storage medium is used
	 * on a server and the values may not be authentic, such as reading from
	 * request cookies. Implementations should not set this to true if the client
	 * is used on a server that reads storage information from authenticated
	 * sources, such as a secure database or file.
	 */
	isServer?: boolean;
};
export type InitializeResult = {
	error: AuthError | null;
};
export type CallRefreshTokenResult = RequestResult<Session>;
export type Pagination = {
	[key: string]: any;
	nextPage: number | null;
	lastPage: number;
	total: number;
};
export type PageParams = {
	/** The page number */
	page?: number;
	/** Number of items returned per page */
	perPage?: number;
};
export type SignOut = {
	/**
	 * Determines which sessions should be
	 * logged out. Global means all
	 * sessions by this account. Local
	 * means only this session. Others
	 * means all other sessions except the
	 * current one. When using others,
	 * there is no sign-out event fired on
	 * the current session!
	 */
	scope?: "global" | "local" | "others";
};
type MFAEnrollParamsBase<T extends FactorType> = {
	/** The type of factor being enrolled. */
	factorType: T;
	/** Human readable name assigned to the factor. */
	friendlyName?: string;
};
type MFAEnrollTOTPParamFields = {
	/** Domain which the user is enrolled with. */
	issuer?: string;
};
export type MFAEnrollTOTPParams = Prettify$1<MFAEnrollParamsBase<"totp"> & MFAEnrollTOTPParamFields>;
type MFAEnrollPhoneParamFields = {
	/** Phone number associated with a factor. Number should conform to E.164 format */
	phone: string;
};
export type MFAEnrollPhoneParams = Prettify$1<MFAEnrollParamsBase<"phone"> & MFAEnrollPhoneParamFields>;
type MFAEnrollWebauthnFields = {};
/**
 * Parameters for enrolling a WebAuthn factor.
 * Creates an unverified WebAuthn factor that must be verified with a credential.
 * @see {@link https://w3c.github.io/webauthn/#sctn-registering-a-new-credential W3C WebAuthn Spec - Registering a New Credential}
 */
export type MFAEnrollWebauthnParams = Prettify$1<MFAEnrollParamsBase<"webauthn"> & MFAEnrollWebauthnFields>;
type AuthMFAEnrollResponseBase<T extends FactorType> = {
	/** ID of the factor that was just enrolled (in an unverified state). */
	id: string;
	/** Type of MFA factor.*/
	type: T;
	/** Friendly name of the factor, useful for distinguishing between factors **/
	friendly_name?: string;
};
type AuthMFAEnrollTOTPResponseFields = {
	/** TOTP enrollment information. */
	totp: {
		/** Contains a QR code encoding the authenticator URI. You can
		 * convert it to a URL by prepending `data:image/svg+xml;utf-8,` to
		 * the value. Avoid logging this value to the console. */
		qr_code: string;
		/** The TOTP secret (also encoded in the QR code). Show this secret
		 * in a password-style field to the user, in case they are unable to
		 * scan the QR code. Avoid logging this value to the console. */
		secret: string;
		/** The authenticator URI encoded within the QR code, should you need
		 * to use it. Avoid loggin this value to the console. */
		uri: string;
	};
};
export type AuthMFAEnrollTOTPResponse = RequestResult<Prettify$1<AuthMFAEnrollResponseBase<"totp"> & AuthMFAEnrollTOTPResponseFields>>;
type AuthMFAEnrollPhoneResponseFields = {
	/** Phone number of the MFA factor in E.164 format. Used to send messages  */
	phone: string;
};
export type AuthMFAEnrollPhoneResponse = RequestResult<Prettify$1<AuthMFAEnrollResponseBase<"phone"> & AuthMFAEnrollPhoneResponseFields>>;
type AuthMFAEnrollWebauthnFields = {};
/**
 * Response type for WebAuthn factor enrollment.
 * Returns the enrolled factor ID and metadata.
 * @see {@link https://w3c.github.io/webauthn/#sctn-registering-a-new-credential W3C WebAuthn Spec - Registering a New Credential}
 */
export type AuthMFAEnrollWebauthnResponse = RequestResult<Prettify$1<AuthMFAEnrollResponseBase<"webauthn"> & AuthMFAEnrollWebauthnFields>>;
export type JwtHeader = {
	alg: "RS256" | "ES256" | "HS256";
	kid: string;
	typ: string;
};
export type RequiredClaims = {
	iss: string;
	sub: string;
	aud: string | string[];
	exp: number;
	iat: number;
	role: string;
	aal: AuthenticatorAssuranceLevels;
	session_id: string;
};
/**
 * JWT Payload containing claims for Velte authentication tokens.
 *
 * Required claims (iss, aud, exp, iat, sub, role, aal, session_id) are inherited from RequiredClaims.
 * All other claims are optional as they can be customized via Custom Access Token Hooks.
 *
 */
export interface JwtPayload extends RequiredClaims {
	email?: string;
	phone?: string;
	is_anonymous?: boolean;
	jti?: string;
	nbf?: number;
	app_metadata?: UserAppMetadata;
	user_metadata?: UserMetadata;
	/**
	 * Authentication Method References.
	 * Supports both RFC-8176 compliant format (string[]) and detailed format (AMREntry[]).
	 * - String format: ['password', 'otp'] - RFC-8176 compliant
	 * - Object format: [{ method: 'password', timestamp: 1234567890 }] - includes timestamps
	 */
	amr?: AMREntry[] | string[];
	ref?: string;
	[key: string]: any;
}
export interface JWK {
	kty: "RSA" | "EC" | "oct";
	key_ops: string[];
	alg?: string;
	kid?: string;
	[key: string]: any;
}
export declare const SIGN_OUT_SCOPES: readonly [
	"global",
	"local",
	"others"
];
export type SignOutScope = (typeof SIGN_OUT_SCOPES)[number];
/**
 * OAuth client grant types supported by the OAuth 2.1 server.
 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
 */
export type OAuthClientGrantType = "authorization_code" | "refresh_token";
/**
 * OAuth client response types supported by the OAuth 2.1 server.
 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
 */
export type OAuthClientResponseType = "code";
/**
 * OAuth client type indicating whether the client can keep credentials confidential.
 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
 */
export type OAuthClientType = "public" | "confidential";
/**
 * OAuth client registration type.
 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
 */
export type OAuthClientRegistrationType = "dynamic" | "manual";
/**
 * OAuth client object returned from the OAuth 2.1 server.
 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
 */
export type OAuthClient = {
	/** Unique identifier for the OAuth client */
	client_id: string;
	/** Human-readable name of the OAuth client */
	client_name: string;
	/** Client secret (only returned on registration and regeneration) */
	client_secret?: string;
	/** Type of OAuth client */
	client_type: OAuthClientType;
	/** Token endpoint authentication method */
	token_endpoint_auth_method: string;
	/** Registration type of the client */
	registration_type: OAuthClientRegistrationType;
	/** URI of the OAuth client */
	client_uri?: string;
	/** URI of the OAuth client's logo */
	logo_uri?: string;
	/** Array of allowed redirect URIs */
	redirect_uris: string[];
	/** Array of allowed grant types */
	grant_types: OAuthClientGrantType[];
	/** Array of allowed response types */
	response_types: OAuthClientResponseType[];
	/** Scope of the OAuth client */
	scope?: string;
	/** Timestamp when the client was created */
	created_at: string;
	/** Timestamp when the client was last updated */
	updated_at: string;
};
/**
 * Parameters for creating a new OAuth client.
 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
 */
export type CreateOAuthClientParams = {
	/** Human-readable name of the OAuth client */
	client_name: string;
	/** URI of the OAuth client */
	client_uri?: string;
	/** Array of allowed redirect URIs */
	redirect_uris: string[];
	/** Array of allowed grant types (optional, defaults to authorization_code and refresh_token) */
	grant_types?: OAuthClientGrantType[];
	/** Array of allowed response types (optional, defaults to code) */
	response_types?: OAuthClientResponseType[];
	/** Scope of the OAuth client */
	scope?: string;
};
/**
 * Parameters for updating an existing OAuth client.
 * All fields are optional. Only provided fields will be updated.
 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
 */
export type UpdateOAuthClientParams = {
	/** Human-readable name of the OAuth client */
	client_name?: string;
	/** URI of the OAuth client */
	client_uri?: string;
	/** URI of the OAuth client's logo */
	logo_uri?: string;
	/** Array of allowed redirect URIs */
	redirect_uris?: string[];
	/** Array of allowed grant types */
	grant_types?: OAuthClientGrantType[];
};
/**
 * Response type for OAuth client operations.
 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
 */
export type OAuthClientResponse = RequestResult<OAuthClient>;
/**
 * Response type for listing OAuth clients.
 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
 */
export type OAuthClientListResponse = {
	data: {
		clients: OAuthClient[];
		aud: string;
	} & Pagination;
	error: null;
} | {
	data: {
		clients: [
		];
	};
	error: AuthError;
};
/**
 * Contains all OAuth client administration methods.
 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
 */
export interface GoTrueAdminOAuthApi {
	/**
	 * Lists all OAuth clients with optional pagination.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 *
	 * This function should only be called on a server. Never expose your `service_role` key in the browser.
	 */
	listClients(params?: PageParams): Promise<OAuthClientListResponse>;
	/**
	 * Creates a new OAuth client.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 *
	 * This function should only be called on a server. Never expose your `service_role` key in the browser.
	 */
	createClient(params: CreateOAuthClientParams): Promise<OAuthClientResponse>;
	/**
	 * Gets details of a specific OAuth client.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 *
	 * This function should only be called on a server. Never expose your `service_role` key in the browser.
	 */
	getClient(clientId: string): Promise<OAuthClientResponse>;
	/**
	 * Updates an existing OAuth client.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 *
	 * This function should only be called on a server. Never expose your `service_role` key in the browser.
	 */
	updateClient(clientId: string, params: UpdateOAuthClientParams): Promise<OAuthClientResponse>;
	/**
	 * Deletes an OAuth client.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 *
	 * This function should only be called on a server. Never expose your `service_role` key in the browser.
	 */
	deleteClient(clientId: string): Promise<{
		data: null;
		error: AuthError | null;
	}>;
	/**
	 * Regenerates the secret for an OAuth client.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 *
	 * This function should only be called on a server. Never expose your `service_role` key in the browser.
	 */
	regenerateClientSecret(clientId: string): Promise<OAuthClientResponse>;
}
/**
 * OAuth client details in an authorization request.
 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
 */
export type OAuthAuthorizationClient = {
	/** Unique identifier for the OAuth client (UUID) */
	id: string;
	/** Human-readable name of the OAuth client */
	name: string;
	/** URI of the OAuth client's website */
	uri: string;
	/** URI of the OAuth client's logo */
	logo_uri: string;
};
/**
 * OAuth authorization details for the consent flow.
 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
 */
export type OAuthAuthorizationDetails = {
	/** The authorization ID */
	authorization_id: string;
	/** Redirect URL - present if user already consented (can be used to trigger immediate redirect) */
	redirect_url?: string;
	/** OAuth client requesting authorization */
	client: OAuthAuthorizationClient;
	/** User object associated with the authorization */
	user: {
		/** User ID (UUID) */
		id: string;
		/** User email */
		email: string;
	};
	/** Space-separated list of requested scopes */
	scope: string;
};
/**
 * Response type for getting OAuth authorization details.
 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
 */
export type AuthOAuthAuthorizationDetailsResponse = RequestResult<OAuthAuthorizationDetails>;
/**
 * Response type for OAuth consent decision (approve/deny).
 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
 */
export type AuthOAuthConsentResponse = RequestResult<{
	/** URL to redirect the user back to the OAuth client */
	redirect_url: string;
}>;
/**
 * An OAuth grant representing a user's authorization of an OAuth client.
 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
 */
export type OAuthGrant = {
	/** OAuth client information */
	client: OAuthAuthorizationClient;
	/** Array of scopes granted to this client */
	scopes: string[];
	/** Timestamp when the grant was created (ISO 8601 date-time) */
	granted_at: string;
};
/**
 * Response type for listing user's OAuth grants.
 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
 */
export type AuthOAuthGrantsResponse = RequestResult<OAuthGrant[]>;
/**
 * Response type for revoking an OAuth grant.
 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
 */
export type AuthOAuthRevokeGrantResponse = RequestResult<{}>;
/**
 * Contains all OAuth 2.1 authorization server user-facing methods.
 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
 *
 * These methods are used to implement the consent page.
 */
export interface AuthOAuthServerApi {
	/**
	 * Retrieves details about an OAuth authorization request.
	 * Used to display consent information to the user.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 *
	 * This method returns authorization details including client info, scopes, and user information.
	 * If the response includes a redirect_uri, it means consent was already given - the caller
	 * should handle the redirect manually if needed.
	 *
	 * @param authorizationId - The authorization ID from the authorization request
	 * @returns Authorization details including client info and requested scopes
	 */
	getAuthorizationDetails(authorizationId: string): Promise<AuthOAuthAuthorizationDetailsResponse>;
	/**
	 * Approves an OAuth authorization request.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 *
	 * @param authorizationId - The authorization ID to approve
	 * @param options - Optional parameters including skipBrowserRedirect
	 * @returns Redirect URL to send the user back to the OAuth client
	 */
	approveAuthorization(authorizationId: string, options?: {
		skipBrowserRedirect?: boolean;
	}): Promise<AuthOAuthConsentResponse>;
	/**
	 * Denies an OAuth authorization request.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 *
	 * @param authorizationId - The authorization ID to deny
	 * @param options - Optional parameters including skipBrowserRedirect
	 * @returns Redirect URL to send the user back to the OAuth client
	 */
	denyAuthorization(authorizationId: string, options?: {
		skipBrowserRedirect?: boolean;
	}): Promise<AuthOAuthConsentResponse>;
	/**
	 * Lists all OAuth grants that the authenticated user has authorized.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 *
	 * @returns Response with array of OAuth grants with client information and granted scopes
	 */
	listGrants(): Promise<AuthOAuthGrantsResponse>;
	/**
	 * Revokes a user's OAuth grant for a specific client.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 *
	 * Revocation marks consent as revoked, deletes active sessions for that OAuth client,
	 * and invalidates associated refresh tokens.
	 *
	 * @param options - Revocation options
	 * @param options.clientId - The OAuth client identifier (UUID) to revoke access for
	 * @returns Empty response on successful revocation
	 */
	revokeGrant(options: {
		clientId: string;
	}): Promise<AuthOAuthRevokeGrantResponse>;
}
type Fetch$4 = typeof fetch;
export declare class GoTrueAdminApi {
	/** Contains all MFA administration methods. */
	mfa: GoTrueAdminMFAApi;
	/**
	 * Contains all OAuth client administration methods.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 */
	oauth: GoTrueAdminOAuthApi;
	protected url: string;
	protected headers: {
		[key: string]: string;
	};
	protected fetch: Fetch$4;
	/**
	 * Creates an admin API client that can be used to manage users and OAuth clients.
	 *
	 * @example
	 * ```ts
	 * import { GoTrueAdminApi } from 'velte-client'
	 *
	 * const admin = new GoTrueAdminApi({
	 *   url: 'http://127.0.0.1:24000/auth/v1',
	 *   headers: { Authorization: `Bearer ${process.env.VELTE_SERVICE_ROLE_KEY}` },
	 * })
	 * ```
	 */
	constructor({ url, headers, fetch, }: {
		url: string;
		headers?: {
			[key: string]: string;
		};
		fetch?: Fetch$4;
	});
	/**
	 * Removes a logged-in session.
	 * @param jwt A valid, logged-in JWT.
	 * @param scope The logout sope.
	 */
	signOut(jwt: string, scope?: SignOutScope): Promise<{
		data: null;
		error: AuthError | null;
	}>;
	/**
	 * Sends an invite link to an email address.
	 * @param email The email address of the user.
	 * @param options Additional options to be included when inviting.
	 */
	inviteUserByEmail(email: string, options?: {
		/** A custom data object to store additional metadata about the user. This maps to the `auth.users.user_metadata` column. */
		data?: object;
		/** The URL which will be appended to the email link sent to the user's email address. Once clicked the user will end up on this URL. */
		redirectTo?: string;
	}): Promise<UserResponse>;
	/**
	 * Generates email links and OTPs to be sent via a custom email provider.
	 * @param email The user's email.
	 * @param options.password User password. For signup only.
	 * @param options.data Optional user metadata. For signup only.
	 * @param options.redirectTo The redirect url which should be appended to the generated link
	 */
	generateLink(params: GenerateLinkParams): Promise<GenerateLinkResponse>;
	/**
	 * Creates a new user.
	 * This function should only be called on a server. Never expose your `service_role` key in the browser.
	 */
	createUser(attributes: AdminUserAttributes): Promise<UserResponse>;
	/**
	 * Get a list of users.
	 *
	 * This function should only be called on a server. Never expose your `service_role` key in the browser.
	 * @param params An object which supports `page` and `perPage` as numbers, to alter the paginated results.
	 */
	listUsers(params?: PageParams): Promise<{
		data: {
			users: User[];
			aud: string;
		} & Pagination;
		error: null;
	} | {
		data: {
			users: [
			];
		};
		error: AuthError;
	}>;
	/**
	 * Get user by id.
	 *
	 * @param uid The user's unique identifier
	 *
	 * This function should only be called on a server. Never expose your `service_role` key in the browser.
	 */
	getUserById(uid: string): Promise<UserResponse>;
	/**
	 * Updates the user data. Changes are applied directly without confirmation flows.
	 *
	 * @param attributes The data you want to update.
	 *
	 * This function should only be called on a server. Never expose your `service_role` key in the browser.
	 */
	updateUserById(uid: string, attributes: AdminUserAttributes): Promise<UserResponse>;
	/**
	 * Delete a user. Requires a `service_role` key.
	 *
	 * @param id The user id you want to remove.
	 * @param shouldSoftDelete If true, then the user will be soft-deleted from the auth schema. Soft deletion allows user identification from the hashed user ID but is not reversible.
	 * Defaults to false for backward compatibility.
	 *
	 * This function should only be called on a server. Never expose your `service_role` key in the browser.
	 */
	deleteUser(id: string, shouldSoftDelete?: boolean): Promise<UserResponse>;
	private _listFactors;
	private _deleteFactor;
	/**
	 * Lists all OAuth clients with optional pagination.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 *
	 * This function should only be called on a server. Never expose your `service_role` key in the browser.
	 */
	private _listOAuthClients;
	/**
	 * Creates a new OAuth client.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 *
	 * This function should only be called on a server. Never expose your `service_role` key in the browser.
	 */
	private _createOAuthClient;
	/**
	 * Gets details of a specific OAuth client.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 *
	 * This function should only be called on a server. Never expose your `service_role` key in the browser.
	 */
	private _getOAuthClient;
	/**
	 * Updates an existing OAuth client.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 *
	 * This function should only be called on a server. Never expose your `service_role` key in the browser.
	 */
	private _updateOAuthClient;
	/**
	 * Deletes an OAuth client.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 *
	 * This function should only be called on a server. Never expose your `service_role` key in the browser.
	 */
	private _deleteOAuthClient;
	/**
	 * Regenerates the secret for an OAuth client.
	 * Only relevant when the OAuth 2.1 server is enabled in Velte Auth.
	 *
	 * This function should only be called on a server. Never expose your `service_role` key in the browser.
	 */
	private _regenerateOAuthClientSecret;
}
export declare const AuthAdminApi: typeof GoTrueAdminApi;
export declare const AuthClient: typeof GoTrueClient;
/**
 * @experimental
 */
declare const internals: {
	/**
	 * @experimental
	 */
	debug: boolean;
};
declare abstract class LockAcquireTimeoutError extends Error {
	readonly isAcquireTimeout = true;
	constructor(message: string);
}
/**
 * Error thrown when the browser Navigator Lock API fails to acquire a lock.
 *
 * @example
 * ```ts
 * import { NavigatorLockAcquireTimeoutError } from 'velte-client'
 *
 * throw new NavigatorLockAcquireTimeoutError('Lock timed out')
 * ```
 */
export declare class NavigatorLockAcquireTimeoutError extends LockAcquireTimeoutError {
}
/**
 * Implements a global exclusive lock using the Navigator LockManager API. It
 * is available on all browsers released after 2022-03-15 with Safari being the
 * last one to release support. If the API is not available, this function will
 * throw. Make sure you check availablility before configuring {@link
 * GoTrueClient}.
 *
 * You can turn on debugging by setting the `velte.gotrue-js.locks.debug`
 * local storage item to `true`.
 *
 * Internals:
 *
 * Since the LockManager API does not preserve stack traces for the async
 * function passed in the `request` method, a trick is used where acquiring the
 * lock releases a previously started promise to run the operation in the `fn`
 * function. The lock waits for that promise to finish (with or without error),
 * while the function will finally wait for the result anyway.
 *
 * @param name Name of the lock to be acquired.
 * @param acquireTimeout If negative, no timeout. If 0 an error is thrown if
 *                       the lock can't be acquired without waiting. If positive, the lock acquire
 *                       will time out after so many milliseconds. An error is
 *                       a timeout if it has `isAcquireTimeout` set to true.
 * @param fn The operation to run once the lock is acquired.
 * @example
 * ```ts
 * await navigatorLock('sync-user', 1000, async () => {
 *   await refreshSession()
 * })
 * ```
 */
export declare function navigatorLock<R>(name: string, acquireTimeout: number, fn: () => Promise<R>): Promise<R>;
/**
 * Implements a global exclusive lock that works only in the current process.
 * Useful for environments like React Native or other non-browser
 * single-process (i.e. no concept of "tabs") environments.
 *
 * Use {@link #navigatorLock} in browser environments.
 *
 * @param name Name of the lock to be acquired.
 * @param acquireTimeout If negative, no timeout. If 0 an error is thrown if
 *                       the lock can't be acquired without waiting. If positive, the lock acquire
 *                       will time out after so many milliseconds. An error is
 *                       a timeout if it has `isAcquireTimeout` set to true.
 * @param fn The operation to run once the lock is acquired.
 * @example
 * ```ts
 * await processLock('migrate', 5000, async () => {
 *   await runMigration()
 * })
 * ```
 */
export declare function processLock<R>(name: string, acquireTimeout: number, fn: () => Promise<R>): Promise<R>;
type GenericRelationship$1 = {
	foreignKeyName: string;
	columns: string[];
	isOneToOne?: boolean;
	referencedRelation: string;
	referencedColumns: string[];
};
type GenericTable$1 = {
	Row: Record<string, unknown>;
	Insert: Record<string, unknown>;
	Update: Record<string, unknown>;
	Relationships: GenericRelationship$1[];
};
type GenericUpdatableView$1 = {
	Row: Record<string, unknown>;
	Insert: Record<string, unknown>;
	Update: Record<string, unknown>;
	Relationships: GenericRelationship$1[];
};
type GenericNonUpdatableView$1 = {
	Row: Record<string, unknown>;
	Relationships: GenericRelationship$1[];
};
type GenericView$1 = GenericUpdatableView$1 | GenericNonUpdatableView$1;
type GenericSetofOption$1 = {
	isSetofReturn?: boolean | undefined;
	isOneToOne?: boolean | undefined;
	isNotNullable?: boolean | undefined;
	to: string;
	from: string;
};
type GenericFunction$1 = {
	Args: Record<string, unknown> | never;
	Returns: unknown;
	SetofOptions?: GenericSetofOption$1;
};
type GenericSchema$1 = {
	Tables: Record<string, GenericTable$1>;
	Views: Record<string, GenericView$1>;
	Functions: Record<string, GenericFunction$1>;
};
interface SupabaseAuthClientOptions extends GoTrueClientOptions {
}
type Fetch$5 = typeof fetch;
export type VelteClientOptions<SchemaName> = {
	/**
	 * The Postgres schema which your tables belong to. Must be on the list of exposed schemas in Velte. Defaults to `public`.
	 */
	db?: {
		schema?: SchemaName;
	};
	auth?: {
		/**
		 * Automatically refreshes the token for logged-in users. Defaults to true.
		 */
		autoRefreshToken?: boolean;
		/**
		 * Optional key name used for storing tokens in local storage.
		 */
		storageKey?: string;
		/**
		 * Whether to persist a logged-in session to storage. Defaults to true.
		 */
		persistSession?: boolean;
		/**
		 * Detect a session from the URL. Used for OAuth login callbacks. Defaults to true.
		 *
		 * Can be set to a function to provide custom logic for determining if a URL contains
		 * a Velte auth callback. The function receives the current URL and parsed parameters,
		 * and should return true if the URL should be processed as a Velte auth callback.
		 *
		 * This is useful when your app uses other OAuth providers (e.g., Facebook Login) that
		 * also return access_token in the URL fragment, which would otherwise be incorrectly
		 * intercepted by Velte Auth.
		 *
		 * @example
		 * ```ts
		 * detectSessionInUrl: (url, params) => {
		 *   // Ignore Facebook OAuth redirects
		 *   if (url.pathname === '/facebook/redirect') return false
		 *   // Use default detection for other URLs
		 *   return Boolean(params.access_token || params.error_description)
		 * }
		 * ```
		 */
		detectSessionInUrl?: boolean | ((url: URL, params: {
			[parameter: string]: string;
		}) => boolean);
		/**
		 * A storage provider. Used to store the logged-in session.
		 */
		storage?: SupabaseAuthClientOptions["storage"];
		/**
		 * A storage provider to store the user profile separately from the session.
		 * Useful when you need to store the session information in cookies,
		 * without bloating the data with the redundant user object.
		 *
		 * @experimental
		 */
		userStorage?: SupabaseAuthClientOptions["userStorage"];
		/**
		 * OAuth flow to use - defaults to implicit flow. PKCE is recommended for mobile and server-side applications.
		 */
		flowType?: SupabaseAuthClientOptions["flowType"];
		/**
		 * If debug messages for authentication client are emitted. Can be used to inspect the behavior of the library.
		 */
		debug?: SupabaseAuthClientOptions["debug"];
		/**
		 * Provide your own locking mechanism based on the environment. By default no locking is done at this time.
		 *
		 * @experimental
		 */
		lock?: SupabaseAuthClientOptions["lock"];
		/**
		 * If there is an error with the query, throwOnError will reject the promise by
		 * throwing the error instead of returning it as part of a successful response.
		 */
		throwOnError?: SupabaseAuthClientOptions["throwOnError"];
	};
	/**
	 * Options passed to the realtime-js instance
	 */
	realtime?: RealtimeClientOptions;
	storage?: StorageClientOptions;
	global?: {
		/**
		 * A custom `fetch` implementation.
		 */
		fetch?: Fetch$5;
		/**
		 * Optional headers for initializing the client.
		 */
		headers?: Record<string, string>;
	};
	/**
	 * Optional function for using a third-party authentication system with
	 * Velte. The function should return an access token or ID token (JWT) by
	 * obtaining it from the third-party auth SDK. Note that this
	 * function may be called concurrently and many times. Use memoization and
	 * locking techniques if this is not supported by the SDKs.
	 *
	 * When set, the `auth` namespace of the Velte client cannot be used.
	 * Create another client if you wish to use Velte Auth and third-party
	 * authentications concurrently in the same application.
	 */
	accessToken?: () => Promise<string | null>;
};
/**
 * Helper types for query results.
 */
export type QueryResult<T> = T extends PromiseLike<infer U> ? U : never;
export type QueryData<T> = T extends PromiseLike<{
	data: infer U;
}> ? Exclude<U, null> : never;
export type QueryError = PostgrestError;
/**
 * Strips internal Velte metadata from Database types.
 * Useful for libraries defining generic constraints on Database types.
 *
 * @example
 * ```typescript
 * type CleanDB = DatabaseWithoutInternals<Database>
 * ```
 */
export type DatabaseWithoutInternals<DB> = Omit<DB, "__InternalSupabase">;
declare class SupabaseAuthClient extends AuthClient {
	constructor(options: SupabaseAuthClientOptions);
}
type IsMatchingArgs$1<FnArgs extends GenericFunction$1["Args"], PassedArgs extends GenericFunction$1["Args"]> = [
	FnArgs
] extends [
	Record<PropertyKey, never>
] ? PassedArgs extends Record<PropertyKey, never> ? true : false : keyof PassedArgs extends keyof FnArgs ? PassedArgs extends FnArgs ? true : false : false;
type MatchingFunctionArgs$1<Fn$1 extends GenericFunction$1, Args extends GenericFunction$1["Args"]> = Fn$1 extends {
	Args: infer A extends GenericFunction$1["Args"];
} ? IsMatchingArgs$1<A, Args> extends true ? Fn$1 : never : false;
type FindMatchingFunctionByArgs$1<FnUnion, Args extends GenericFunction$1["Args"]> = FnUnion extends infer Fn extends GenericFunction$1 ? MatchingFunctionArgs$1<Fn, Args> : false;
type TablesAndViews<Schema extends GenericSchema$1> = Schema["Tables"] & Exclude<Schema["Views"], "">;
type ExactMatch$1<T, S> = [
	T
] extends [
	S
] ? ([
	S
] extends [
	T
] ? true : false) : false;
type ExtractExactFunction$1<Fns, Args> = Fns extends infer F ? F extends GenericFunction$1 ? ExactMatch$1<F["Args"], Args> extends true ? F : never : never : never;
type IsNever$1<T> = [
	T
] extends [
	never
] ? true : false;
type RpcFunctionNotFound$1<FnName> = {
	Row: any;
	Result: {
		error: true;
	} & "Couldn't infer function definition matching provided arguments";
	RelationName: FnName;
	Relationships: null;
};
type CrossSchemaError$1<TableRef extends string> = {
	error: true;
} & `Function returns SETOF from a different schema ('${TableRef}'). Use .overrideTypes<YourReturnType>() to specify the return type explicitly.`;
type GetRpcFunctionFilterBuilderByArgs$1<Schema extends GenericSchema$1, FnName extends string & keyof Schema["Functions"], Args> = {
	0: Schema["Functions"][FnName];
	1: IsAny$1<Schema> extends true ? any : IsNever$1<Args> extends true ? IsNever$1<ExtractExactFunction$1<Schema["Functions"][FnName], Args>> extends true ? LastOf$1<Schema["Functions"][FnName]> : ExtractExactFunction$1<Schema["Functions"][FnName], Args> : Args extends Record<PropertyKey, never> ? LastOf$1<Schema["Functions"][FnName]> : Args extends GenericFunction$1["Args"] ? IsNever$1<LastOf$1<FindMatchingFunctionByArgs$1<Schema["Functions"][FnName], Args>>> extends true ? LastOf$1<Schema["Functions"][FnName]> : LastOf$1<FindMatchingFunctionByArgs$1<Schema["Functions"][FnName], Args>> : ExtractExactFunction$1<Schema["Functions"][FnName], Args> extends GenericFunction$1 ? ExtractExactFunction$1<Schema["Functions"][FnName], Args> : any;
}[1] extends infer Fn ? IsAny$1<Fn> extends true ? {
	Row: any;
	Result: any;
	RelationName: FnName;
	Relationships: null;
} : Fn extends GenericFunction$1 ? {
	Row: Fn["SetofOptions"] extends GenericSetofOption$1 ? Fn["SetofOptions"]["to"] extends keyof TablesAndViews<Schema> ? TablesAndViews<Schema>[Fn["SetofOptions"]["to"]]["Row"] : Fn["Returns"] extends any[] ? Fn["Returns"][number] extends Record<string, unknown> ? Fn["Returns"][number] : CrossSchemaError$1<Fn["SetofOptions"]["to"] & string> : Fn["Returns"] extends Record<string, unknown> ? Fn["Returns"] : CrossSchemaError$1<Fn["SetofOptions"]["to"] & string> : Fn["Returns"] extends any[] ? Fn["Returns"][number] extends Record<string, unknown> ? Fn["Returns"][number] : never : Fn["Returns"] extends Record<string, unknown> ? Fn["Returns"] : never;
	Result: Fn["SetofOptions"] extends GenericSetofOption$1 ? Fn["SetofOptions"]["isSetofReturn"] extends true ? Fn["SetofOptions"]["isOneToOne"] extends true ? Fn["Returns"][] : Fn["Returns"] : Fn["Returns"] : Fn["Returns"];
	RelationName: Fn["SetofOptions"] extends GenericSetofOption$1 ? Fn["SetofOptions"]["to"] : FnName;
	Relationships: Fn["SetofOptions"] extends GenericSetofOption$1 ? Fn["SetofOptions"]["to"] extends keyof Schema["Tables"] ? Schema["Tables"][Fn["SetofOptions"]["to"]]["Relationships"] : Fn["SetofOptions"]["to"] extends keyof Schema["Views"] ? Schema["Views"][Fn["SetofOptions"]["to"]]["Relationships"] : null : null;
} : Fn extends false ? RpcFunctionNotFound$1<FnName> : RpcFunctionNotFound$1<FnName> : RpcFunctionNotFound$1<FnName>;
//#endregion
//#region src/VelteClient.d.ts
/**
 * Velte Client.
 *
 * An isomorphic Javascript client for interacting with Postgres.
 */
export declare class VelteClient<Database = any, SchemaNameOrClientOptions extends (string & keyof Omit<Database, "__InternalSupabase">) | {
	PostgrestVersion: string;
} = ("public" extends keyof Omit<Database, "__InternalSupabase"> ? "public" : string & keyof Omit<Database, "__InternalSupabase">), SchemaName extends string & keyof Omit<Database, "__InternalSupabase"> = (SchemaNameOrClientOptions extends string & keyof Omit<Database, "__InternalSupabase"> ? SchemaNameOrClientOptions : "public" extends keyof Omit<Database, "__InternalSupabase"> ? "public" : string & keyof Omit<Omit<Database, "__InternalSupabase">, "__InternalSupabase">), Schema extends (Omit<Database, "__InternalSupabase">[SchemaName] extends GenericSchema$1 ? Omit<Database, "__InternalSupabase">[SchemaName] : never) = (Omit<Database, "__InternalSupabase">[SchemaName] extends GenericSchema$1 ? Omit<Database, "__InternalSupabase">[SchemaName] : never), ClientOptions extends {
	PostgrestVersion: string;
} = (SchemaNameOrClientOptions extends string & keyof Omit<Database, "__InternalSupabase"> ? Database extends {
	__InternalSupabase: {
		PostgrestVersion: string;
	};
} ? Database["__InternalSupabase"] : {
	PostgrestVersion: "12";
} : SchemaNameOrClientOptions extends {
	PostgrestVersion: string;
} ? SchemaNameOrClientOptions : never)> {
	protected supabaseUrl: string;
	protected supabaseKey: string;
	/**
	 * Velte Auth allows you to create and manage user sessions for access to data that is secured by access policies.
	 */
	auth: SupabaseAuthClient;
	realtime: RealtimeClient;
	/**
	 * Velte Storage allows you to manage user-generated content, such as photos or videos.
	 */
	storage: StorageClient;
	protected realtimeUrl: URL;
	protected authUrl: URL;
	protected storageUrl: URL;
	protected functionsUrl: URL;
	protected rest: PostgrestClient<Database, ClientOptions, SchemaName>;
	protected storageKey: string;
	protected fetch?: Fetch$5;
	protected changedAccessToken?: string;
	protected accessToken?: () => Promise<string | null>;
	protected headers: Record<string, string>;
	/**
	 * Create a new client for use in the browser.
	 * @param supabaseUrl The unique Velte URL which is supplied when you create a new project in your project dashboard.
	 * @param supabaseKey The unique Velte Key which is supplied when you create a new project in your project dashboard.
	 * @param options.db.schema You can switch in between schemas. The schema needs to be on the list of exposed schemas inside Velte.
	 * @param options.auth.autoRefreshToken Set to "true" if you want to automatically refresh the token before expiring.
	 * @param options.auth.persistSession Set to "true" if you want to automatically save the user session into local storage.
	 * @param options.auth.detectSessionInUrl Set to "true" if you want to automatically detects OAuth grants in the URL and signs in the user.
	 * @param options.realtime Options passed along to realtime-js constructor.
	 * @param options.storage Options passed along to the storage-js constructor.
	 * @param options.global.fetch A custom fetch implementation.
	 * @param options.global.headers Any additional headers to send with each network request.
	 * @example
	 * ```ts
	 * import { createClient } from 'velte-client'
	 *
	 * const velte = createClient('http://127.0.0.1:24000', 'public-anon-key')
	 * const { data } = await velte.from('profiles').select('*')
	 * ```
	 */
	constructor(supabaseUrl: string, supabaseKey: string, options?: VelteClientOptions<SchemaName>);
	/**
	 * Velte Functions allows you to deploy and invoke edge functions.
	 */
	get functions(): FunctionsClient;
	from<TableName extends string & keyof Schema["Tables"], Table extends Schema["Tables"][TableName]>(relation: TableName): PostgrestQueryBuilder<ClientOptions, Schema, Table, TableName>;
	from<ViewName extends string & keyof Schema["Views"], View extends Schema["Views"][ViewName]>(relation: ViewName): PostgrestQueryBuilder<ClientOptions, Schema, View, ViewName>;
	/**
	 * Select a schema to query or perform an function (rpc) call.
	 *
	 * The schema needs to be on the list of exposed schemas inside Velte.
	 *
	 * @param schema - The schema to query
	 */
	schema<DynamicSchema extends string & keyof Omit<Database, "__InternalSupabase">>(schema: DynamicSchema): PostgrestClient<Database, ClientOptions, DynamicSchema, Database[DynamicSchema] extends GenericSchema$1 ? Database[DynamicSchema] : any>;
	/**
	 * Perform a function call.
	 *
	 * @param fn - The function name to call
	 * @param args - The arguments to pass to the function call
	 * @param options - Named parameters
	 * @param options.head - When set to `true`, `data` will not be returned.
	 * Useful if you only need the count.
	 * @param options.get - When set to `true`, the function will be called with
	 * read-only access mode.
	 * @param options.count - Count algorithm to use to count rows returned by the
	 * function. Only applicable for [set-returning
	 * functions](https://www.postgresql.org/docs/current/functions-srf.html).
	 *
	 * `"exact"`: Exact but slow count algorithm. Performs a `COUNT(*)` under the
	 * hood.
	 *
	 * `"planned"`: Approximated but fast count algorithm. Uses the Postgres
	 * statistics under the hood.
	 *
	 * `"estimated"`: Uses exact count for low numbers and planned count for high
	 * numbers.
	 */
	rpc<FnName extends string & keyof Schema["Functions"], Args extends Schema["Functions"][FnName]["Args"] = never, FilterBuilder extends GetRpcFunctionFilterBuilderByArgs$1<Schema, FnName, Args> = GetRpcFunctionFilterBuilderByArgs$1<Schema, FnName, Args>>(fn: FnName, args?: Args, options?: {
		head?: boolean;
		get?: boolean;
		count?: "exact" | "planned" | "estimated";
	}): PostgrestFilterBuilder<ClientOptions, Schema, FilterBuilder["Row"], FilterBuilder["Result"], FilterBuilder["RelationName"], FilterBuilder["Relationships"], "RPC">;
	/**
	 * Creates a Realtime channel with Broadcast, Presence, and Postgres Changes.
	 *
	 * @param {string} name - The name of the Realtime channel.
	 * @param {Object} opts - The options to pass to the Realtime channel.
	 *
	 */
	channel(name: string, opts?: RealtimeChannelOptions): RealtimeChannel;
	/**
	 * Returns all Realtime channels.
	 */
	getChannels(): RealtimeChannel[];
	/**
	 * Unsubscribes and removes Realtime channel from Realtime client.
	 *
	 * @param {RealtimeChannel} channel - The name of the Realtime channel.
	 *
	 */
	removeChannel(channel: RealtimeChannel): Promise<"ok" | "timed out" | "error">;
	/**
	 * Unsubscribes and removes all Realtime channels from Realtime client.
	 */
	removeAllChannels(): Promise<("ok" | "timed out" | "error")[]>;
	private _getAccessToken;
	private _initSupabaseAuthClient;
	private _initRealtimeClient;
	private _listenForAuthEvents;
	private _handleTokenChanged;
}
//#endregion
//#region src/index.d.ts
/**
 * Creates a new Velte Client.
 *
 * @example
 * ```ts
 * import { createClient } from 'velte-client'
 *
 * const velte = createClient('http://127.0.0.1:24000', 'public-anon-key')
 * const { data, error } = await velte.from('profiles').select('*')
 * ```
 */
export declare const createClient: <Database = any, SchemaNameOrClientOptions extends (string & keyof Omit<Database, "__InternalSupabase">) | {
	PostgrestVersion: string;
} = ("public" extends keyof Omit<Database, "__InternalSupabase"> ? "public" : string & keyof Omit<Database, "__InternalSupabase">), SchemaName extends string & keyof Omit<Database, "__InternalSupabase"> = (SchemaNameOrClientOptions extends string & keyof Omit<Database, "__InternalSupabase"> ? SchemaNameOrClientOptions : "public" extends keyof Omit<Database, "__InternalSupabase"> ? "public" : string & keyof Omit<Omit<Database, "__InternalSupabase">, "__InternalSupabase">)>(supabaseUrl: string, supabaseKey: string, options?: VelteClientOptions<SchemaName>) => VelteClient<Database, SchemaNameOrClientOptions, SchemaName>;
/** The version of this package. */
export declare const VERSION: string;

export {
	Prettify$1 as Prettify,
	Session as AuthSession,
	User as AuthUser,
	WeakPasswordReasons$1 as WeakPasswordReasons,
	internals as lockInternals,
};

export {};

/** The same client under the name older code may use. */
export { VelteClient as SupabaseClient };
export type { VelteClientOptions as SupabaseClientOptions };
